#!/usr/bin/env python3
"""Validate blog drafts and published posts.

A valid file has complete front matter, a real YYYY-MM-DD date, no
placeholder markers, and existing image assets.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_FIELDS = ("title", "date", "project", "type", "tags")
VALID_TYPES = ("incident", "concept", "decision", "postmortem")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
POST_NAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)\.md$")
PLACEHOLDER_RE = re.compile(r"\bPLACEHOLDER(?:_[A-Za-z0-9_]+)?\b")
ASSET_RE = re.compile(
    r"(?<![\w/])/?(assets)/(drafts|img)/"
    r"[A-Za-z0-9][A-Za-z0-9._/-]*\.(?:svg|png|jpe?g|webp|gif)",
    re.IGNORECASE,
)


class ValidationError(Exception):
    pass


@dataclass
class PostMeta:
    kind: str
    path: Path
    slug: str
    title: str
    date: dt.date
    project: str
    post_type: str
    tags: List[str]
    assets: List[str]


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def parse_front_matter(text: str):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValidationError("missing opening '---' front matter")

    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise ValidationError("missing closing '---' front matter")

    front_matter_lines = lines[1:end]
    body = "\n".join(lines[end + 1 :])
    data = {}

    for offset, line in enumerate(front_matter_lines, start=2):
        if "placeholder" in line.lower():
            raise ValidationError(
                f"front matter line {offset} contains a placeholder marker"
            )
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1] in (" ", "\t"):
            continue
        if ":" not in line:
            raise ValidationError(
                f"front matter line {offset} is not a key/value pair"
            )
        key, value = line.split(":", 1)
        key = key.strip()
        if not key:
            raise ValidationError(f"front matter line {offset} has an empty key")
        data[key] = value.strip()

    return data, body


def parse_tags(raw: str, path: Path) -> List[str]:
    value = raw.strip()
    if not value or value == "[]":
        raise ValidationError(f"{path}: tags must not be empty")
    if value.startswith("[") and value.endswith("]"):
        items = []
        for item in value[1:-1].split(","):
            item = _unquote(item)
            if item:
                items.append(item)
        if not items:
            raise ValidationError(f"{path}: tags must not be empty")
        return items
    return [value]


def extract_assets(body: str) -> List[str]:
    found = set()
    for match in ASSET_RE.finditer(body):
        path = "/" + match.group(0).lstrip("/")
        found.add(path)
    return sorted(found)


def validate_file(path: Path, root: Path = ROOT, kind: Optional[str] = None) -> PostMeta:
    path = Path(path)
    if not path.is_absolute():
        path = root / path
    if not path.is_file():
        raise ValidationError(f"{path}: file not found")

    if kind is None:
        if path.parent.name == "drafts":
            kind = "draft"
        else:
            kind = "post"

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"{path}: cannot read file: {exc}") from exc

    data, body = parse_front_matter(text)
    missing = [field for field in REQUIRED_FIELDS if field not in data]
    if missing:
        raise ValidationError(
            f"{path}: missing required front matter field(s): {', '.join(missing)}"
        )

    title = _unquote(data["title"])
    if not title:
        raise ValidationError(f"{path}: title must not be empty")

    raw_date = data["date"].strip()
    if not DATE_RE.fullmatch(raw_date):
        raise ValidationError(
            f"{path}: date must be an uncommented YYYY-MM-DD value, got {raw_date!r}"
        )
    try:
        post_date = dt.date.fromisoformat(raw_date)
    except ValueError as exc:
        raise ValidationError(f"{path}: invalid date {raw_date!r}") from exc

    project = _unquote(data["project"])
    if not project:
        raise ValidationError(f"{path}: project must not be empty")

    post_type = _unquote(data["type"]).lower()
    if post_type not in VALID_TYPES:
        raise ValidationError(
            f"{path}: type must be one of {', '.join(VALID_TYPES)}, got {post_type!r}"
        )

    tags = parse_tags(data["tags"], path)

    placeholder = PLACEHOLDER_RE.search(body)
    if placeholder:
        raise ValidationError(
            f"{path}: unresolved placeholder token {placeholder.group(0)!r} in body"
        )

    if kind == "post":
        match = POST_NAME_RE.fullmatch(path.name)
        if not match:
            raise ValidationError(
                f"{path}: published filename must be YYYY-MM-DD-slug.md"
            )
        filename_date, slug = match.groups()
        if filename_date != raw_date:
            raise ValidationError(
                f"{path}: filename date {filename_date} does not match front matter date {raw_date}"
            )
    else:
        slug = path.stem
        if not slug or slug.startswith("."):
            raise ValidationError(f"{path}: draft filename must be a valid slug")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", slug):
        raise ValidationError(
            f"{path}: slug must contain only letters, digits, dots, underscores, and hyphens"
        )

    assets = extract_assets(body)
    if kind == "post":
        draft_refs = [asset for asset in assets if asset.startswith("/assets/drafts/")]
        if draft_refs:
            raise ValidationError(
                f"{path}: published post still references draft asset(s): {', '.join(draft_refs)}"
            )

    for asset in assets:
        asset_path = root / asset.lstrip("/")
        if not asset_path.is_file():
            raise ValidationError(f"{path}: referenced asset not found: {asset}")

    return PostMeta(
        kind=kind,
        path=path,
        slug=slug,
        title=title,
        date=post_date,
        project=project,
        post_type=post_type,
        tags=tags,
        assets=assets,
    )


def date_hint(path: Path) -> Optional[dt.date]:
    """Best-effort date lookup used to decide whether a draft is due."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        if line.startswith("date:"):
            value = line.split(":", 1)[1].strip().split(maxsplit=1)[0]
            if DATE_RE.fullmatch(value):
                try:
                    return dt.date.fromisoformat(value)
                except ValueError:
                    return None
            return None
    return None


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="Markdown files to validate (default: all _posts/*.md)",
    )
    args = parser.parse_args(argv)

    files = args.files or sorted((ROOT / "_posts").glob("*.md"))
    errors = []
    for path in files:
        try:
            meta = validate_file(path, root=ROOT)
        except ValidationError as exc:
            errors.append(str(exc))
        else:
            print(f"OK {meta.kind}: {meta.path.relative_to(ROOT)}")

    if errors:
        for error in errors:
            print(f"ERROR {error}", file=sys.stderr)
        return 1
    print(f"Validated {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
