#!/usr/bin/env python3
"""Publish blog drafts whose front matter date is due.

For each due draft, create a branch/PR with the post and only its referenced
figures, then enable auto-merge. Merging to main triggers GitHub Pages.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    from backports.zoneinfo import ZoneInfo  # type: ignore

from validate_post import (
    ROOT,
    ValidationError,
    date_hint,
    extract_assets,
    validate_file,
)

TZ = ZoneInfo("Europe/Rome")
DRAFTS = ROOT / "drafts"
DRAFT_ASSETS = ROOT / "assets" / "drafts"
POSTS = ROOT / "_posts"


def log(message: str) -> None:
    print(f"[publish-due] {message}", flush=True)


def run(
    cmd: List[str],
    *,
    cwd: Path = ROOT,
    check: bool = True,
    input_text: Optional[str] = None,
) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        text=True,
        input=input_text,
        capture_output=True,
    )
    if check and proc.returncode != 0:
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        details = "\n".join(part for part in (stdout, stderr) if part)
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}"
            + (f"\n{details}" if details else "")
        )
    return proc


def acquire_lock():
    git_dir = Path(run(["git", "rev-parse", "--absolute-git-dir"]).stdout.strip())
    lock_file = open(git_dir / "publish-due.lock", "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("another publish run is in progress; exiting")
        lock_file.close()
        return None
    return lock_file


def release_lock(lock_file) -> None:
    try:
        fcntl.flock(lock_file, fcntl.LOCK_UN)
    finally:
        lock_file.close()


def repo_slug() -> str:
    return run(
        ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]
    ).stdout.strip()


def verify_prerequisites(repo: str) -> None:
    if shutil.which("gh") is None:
        raise RuntimeError("gh CLI is not installed or not on PATH")
    auth = run(["gh", "auth", "status"], check=False)
    if auth.returncode != 0:
        raise RuntimeError("gh is not authenticated; run 'gh auth login'")

    info = json.loads(run(["gh", "api", f"repos/{repo}"]).stdout)
    if not info.get("allow_auto_merge"):
        raise RuntimeError(
            f"auto-merge is disabled on {repo}; enable 'Allow auto-merge' in repo settings"
        )

    protection = run(
        [
            "gh",
            "api",
            f"repos/{repo}/branches/main/protection/required_status_checks",
        ],
        check=False,
    )
    if protection.returncode != 0:
        raise RuntimeError(
            "main has no required status checks; configure branch protection "
            "requiring the CI 'build' check before using auto-merge"
        )
    checks = json.loads(protection.stdout or "{}")
    contexts = list(checks.get("contexts") or [])
    for check in checks.get("checks") or []:
        context = check.get("context") if isinstance(check, dict) else None
        if context and context not in contexts:
            contexts.append(context)
    if "build" not in contexts:
        raise RuntimeError(
            "main branch protection does not require the CI 'build' check; "
            "auto-merge would not wait for CI"
        )


def fetch_main() -> None:
    run(["git", "fetch", "origin", "main"])


def origin_post_slugs() -> dict:
    out = run(
        ["git", "ls-tree", "-r", "--name-only", "origin/main", "--", "_posts"]
    ).stdout
    slugs = {}
    for line in out.splitlines():
        name = Path(line).name
        match = re.match(r"^\d{4}-\d{2}-\d{2}-(.+)\.md$", name)
        if match:
            slugs[match.group(1)] = line
    return slugs


def origin_img_assets() -> set:
    out = run(
        ["git", "ls-tree", "-r", "--name-only", "origin/main", "--", "assets/img"]
    ).stdout
    assets = set()
    for line in out.splitlines():
        if not line:
            continue
        assets.add(Path(line).relative_to("assets/img").as_posix())
    return assets


def discover_due(
    today: dt.date, only_slug: Optional[str]
) -> tuple:
    due = []
    errors = []
    warnings = []

    if not DRAFTS.is_dir():
        return due, errors, warnings

    for path in sorted(DRAFTS.glob("*.md")):
        if only_slug and path.stem != only_slug:
            continue
        hint = date_hint(path)
        if hint is None:
            message = f"{path.name}: missing or invalid date; cannot schedule"
            if only_slug:
                errors.append(message)
            else:
                warnings.append(message)
            continue
        if hint > today:
            if only_slug:
                warnings.append(
                    f"{path.name}: scheduled for {hint.isoformat()}, not due yet"
                )
            continue
        try:
            meta = validate_file(path, root=ROOT, kind="draft")
        except ValidationError as exc:
            errors.append(str(exc))
            continue
        due.append(meta)

    return due, errors, warnings


def draft_assets_for(meta) -> List[tuple]:
    assets = []
    for asset in meta.assets:
        if not asset.startswith("/assets/drafts/"):
            continue
        rel = asset[len("/assets/drafts/") :]
        rel_path = Path(rel)
        if not rel or rel_path.is_absolute() or ".." in rel_path.parts:
            raise ValidationError(f"{meta.path}: unsafe draft asset path {asset!r}")
        source = DRAFT_ASSETS / rel_path
        if not source.is_file():
            raise ValidationError(f"{meta.path}: draft asset missing: {asset}")
        assets.append((rel_path.as_posix(), source))
    return assets


def find_prs(repo: str, branch: str) -> list:
    proc = run(
        [
            "gh",
            "pr",
            "list",
            "--repo",
            repo,
            "--head",
            branch,
            "--state",
            "all",
            "--json",
            "number,state,url",
        ]
    )
    return json.loads(proc.stdout or "[]")


def remote_branch_exists(branch: str) -> bool:
    out = run(
        ["git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}"]
    ).stdout.strip()
    return bool(out)


def cleanup_published_drafts(published_slugs: dict) -> None:
    if not DRAFTS.is_dir():
        return

    draft_files = sorted(DRAFTS.glob("*.md"))
    refs_by_draft = {}
    for path in draft_files:
        refs = set()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        for asset in extract_assets(text):
            if not asset.startswith("/assets/drafts/"):
                continue
            rel = asset[len("/assets/drafts/") :]
            rel_path = Path(rel)
            if rel and not rel_path.is_absolute() and ".." not in rel_path.parts:
                refs.add(rel_path.as_posix())
        refs_by_draft[path] = refs

    for path in draft_files:
        if path.stem not in published_slugs:
            continue
        if not path.exists():
            continue
        refs = refs_by_draft.get(path, set())
        path.unlink()
        log(f"removed published draft {path.relative_to(ROOT)}")

        still_referenced = set()
        for other, other_refs in refs_by_draft.items():
            if other == path or not other.exists():
                continue
            still_referenced |= other_refs

        for rel in sorted(refs - still_referenced):
            asset_path = DRAFT_ASSETS / rel
            if asset_path.is_file():
                asset_path.unlink()
                log(
                    f"removed draft-only figure {asset_path.relative_to(ROOT)}"
                )


def publish_one(meta, repo: str, origin_imgs: set) -> str:
    slug = meta.slug
    branch = f"publish/{slug}"
    date_prefix = meta.date.isoformat()
    target_name = f"{date_prefix}-{slug}.md"

    assets = draft_assets_for(meta)
    for rel, _source in assets:
        if rel in origin_imgs:
            raise RuntimeError(
                f"asset collision: assets/img/{rel} already exists on main"
            )

    prs = find_prs(repo, branch)
    for pr in prs:
        state = pr.get("state")
        if state == "OPEN":
            log(f"skipping {slug}: open PR {pr.get('url')}")
            return "skipped"
        if state == "MERGED":
            log(f"skipping {slug}: PR already merged {pr.get('url')}")
            return "skipped"
    if prs:
        urls = ", ".join(pr.get("url", "?") for pr in prs)
        raise RuntimeError(
            f"{slug}: a closed, unmerged PR already exists ({urls}); "
            "delete the publish branch or resolve it first"
        )
    if remote_branch_exists(branch):
        raise RuntimeError(
            f"{slug}: remote branch {branch} exists without an open PR; "
            "delete it or resolve it first"
        )

    run(["git", "branch", "-D", branch], check=False)

    temp_root = Path(tempfile.mkdtemp(prefix="blog-publish-"))
    worktree = temp_root / "repo"
    try:
        run(["git", "worktree", "add", "-b", branch, str(worktree), "origin/main"])

        target_post = worktree / "_posts" / target_name
        target_post.parent.mkdir(parents=True, exist_ok=True)
        text = meta.path.read_text(encoding="utf-8")
        rewritten = re.sub(
            r"(?<![\w/])/?assets/drafts/", "/assets/img/", text
        )
        if "assets/drafts/" in rewritten:
            raise RuntimeError(f"{slug}: draft asset links were not fully rewritten")
        target_post.write_text(rewritten, encoding="utf-8")

        copied = []
        for rel, source in assets:
            dest = worktree / "assets" / "img" / rel
            if dest.exists():
                raise RuntimeError(
                    f"asset collision: assets/img/{rel} already exists in the publish branch"
                )
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
            copied.append(rel)

        validate_file(target_post, root=worktree, kind="post")

        paths = [f"_posts/{target_name}"] + [
            f"assets/img/{rel}" for rel in copied
        ]
        run(["git", "add", "--", *paths], cwd=worktree)
        run(
            ["git", "commit", "-m", f"post: publish {slug}"],
            cwd=worktree,
        )
        run(["git", "push", "-u", "origin", branch], cwd=worktree)

        body = (
            f"Automated publish for `drafts/{slug}.md`.\n\n"
            f"- **Post:** {meta.title}\n"
            f"- **Publish date:** {date_prefix}\n"
            f"- **Figures:** {len(copied)}\n\n"
            "Generated by `scripts/publish_due.py`.\n"
        )
        created = run(
            [
                "gh",
                "pr",
                "create",
                "--repo",
                repo,
                "--base",
                "main",
                "--head",
                branch,
                "--title",
                f"post: publish {meta.title}",
                "--body",
                body,
            ]
        )
        pr_url = created.stdout.strip().splitlines()[-1].strip()
        log(f"opened PR for {slug}: {pr_url}")

        run(["gh", "pr", "merge", pr_url, "--auto", "--squash", "--repo", repo])
        log(f"auto-merge enabled for {slug} (waits for CI 'build' check)")
        return pr_url
    finally:
        run(["git", "worktree", "remove", "--force", str(worktree)], check=False)
        shutil.rmtree(temp_root, ignore_errors=True)
        run(["git", "branch", "-D", branch], check=False)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate and show what would be published without changing anything",
    )
    parser.add_argument(
        "--date",
        help="override today's date (YYYY-MM-DD), useful for testing",
    )
    parser.add_argument(
        "--slug",
        help="only consider this draft slug",
    )
    args = parser.parse_args(argv)

    if args.date:
        try:
            today = dt.date.fromisoformat(args.date)
        except ValueError:
            log(f"invalid --date value: {args.date!r}")
            return 2
    else:
        today = dt.datetime.now(TZ).date()

    if args.dry_run:
        due, errors, warnings = discover_due(today, args.slug)
        for warning in warnings:
            log(f"warning: {warning}")
        for meta in due:
            try:
                assets = draft_assets_for(meta)
            except ValidationError as exc:
                errors.append(str(exc))
                continue
            rel_assets = ", ".join(rel for rel, _ in assets) or "(none)"
            log(
                f"WOULD publish {meta.path.name} -> _posts/{meta.date.isoformat()}-{meta.slug}.md "
                f"(figures: {rel_assets})"
            )
        for error in errors:
            log(f"ERROR {error}")
        if not due and not errors:
            log(f"no drafts due on {today.isoformat()}")
        return 1 if errors else 0

    lock_file = acquire_lock()
    if lock_file is None:
        return 0
    try:
        fetch_main()
        published = origin_post_slugs()
        cleanup_published_drafts(published)

        due, errors, warnings = discover_due(today, args.slug)
        for warning in warnings:
            log(f"warning: {warning}")

        candidates = [meta for meta in due if meta.slug not in published]
        for meta in due:
            if meta.slug in published:
                log(f"skipping {meta.slug}: already on origin/main")

        if candidates:
            repo = repo_slug()
            verify_prerequisites(repo)
            origin_imgs = origin_img_assets()
            for meta in candidates:
                try:
                    publish_one(meta, repo, origin_imgs)
                except Exception as exc:
                    errors.append(f"{meta.path.name}: {exc}")
                    log(f"ERROR {meta.path.name}: {exc}")
        elif not errors:
            log(f"no drafts due on {today.isoformat()}")

        for error in errors:
            log(f"ERROR {error}")
        return 1 if errors else 0
    except Exception as exc:
        log(f"ERROR {exc}")
        return 1
    finally:
        release_lock(lock_file)


if __name__ == "__main__":
    sys.exit(main())
