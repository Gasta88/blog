# Field Notes

Source for my technical blog, published at <https://gasta88.github.io/blog/>.

The goal is re-learning: writing each piece is how I consolidate how a project's internals actually work. Audience and networking are secondary.

## Stack

- GitHub Pages, Jekyll via GitHub Actions, plain Markdown
- Repo: `Gasta88/blog` (project Pages, served under `/blog/`)
- URL scheme: `/blog/YYYY/MM/slug/`
- Feed and sitemap via `jekyll-feed` and `jekyll-sitemap`

## Layout

```
_config.yml          site config (URL, permalink, plugins)
_layouts/            default, home, post, page
_includes/           head, header, footer
_posts/              published and scheduled posts
drafts/              local-only drafts (git-ignored, excluded from the build)
assets/drafts/       draft-only figures (git-ignored, served locally for preview)
assets/img/          published post figures (tracked, deployed)
templates/post.md    copyable post skeleton (excluded from the build)
assets/css/style.css hand-written stylesheet
WRITING.md           voice, post-type, linking, and vetting rules
SCHEDULING.md        scheduled publishing via GitHub Actions
scripts/             post validation
```

## Write a post

1. Copy `templates/post.md` to `drafts/slug.md` and write there. Put figures in `assets/drafts/` and link them as `/assets/drafts/...`.
2. Fill the front matter: `title`, `date`, `project`, `type`, `tags`.
3. Read `WRITING.md` first — every post type has one required paragraph.
4. When it is approved, move the post to `_posts/YYYY-MM-DD-slug.md` and its figures to `assets/img/`, update the links, preview locally, then push both together to `main`. The filename date must match the `date` front matter field.

Future-dated posts are hidden from the rendered site until their date (`future: false`). The daily GitHub Actions build reveals them on their date, and each push to `main` triggers an immediate build. Anything in `_posts/` is visible in the public repo, so keep unpublished pieces in `drafts/` until they are approved. To preview future-dated posts locally, build with `--future`.

## Drafts

`drafts/` is git-ignored and excluded from the Jekyll build. Keep works-in-progress there; nothing in it reaches GitHub or the published site. Draft figures live in `assets/drafts/`, also git-ignored; Jekyll still copies them into the local build so previews render, while GitHub Pages never sees them. Move a piece into `_posts/` only when it is approved, and move its figures into `assets/img/` in the same commit. To schedule it for its front matter `date`, see `SCHEDULING.md`.

## Local preview

The system Ruby on this machine is 2.6, which is too old for the `github-pages` gem. Use Docker instead of adding a Gemfile:

```bash
docker run --rm -it \
  -v "$PWD:/srv/jekyll" \
  -p 4000:4000 \
  jekyll/jekyll:4 \
  jekyll serve --livereload --future
```

Then open <http://localhost:4000/blog/>. The Docker image is Jekyll 4; GitHub Pages builds with Jekyll 3.9, so avoid version-specific features and treat the live build as authoritative.

Build-only check:

```bash
docker run --rm -v "$PWD:/srv/jekyll" -w /srv/jekyll jekyll/jekyll:4 jekyll build
```

## Deploy

Pushing to `main` triggers `.github/workflows/pages.yml`, which validates posts, builds with `actions/jekyll-build-pages`, and deploys to GitHub Pages. The workflow also runs daily at 00:17 UTC to reveal posts on their date, and can be triggered manually with `workflow_dispatch`. Repository Settings → Pages → Source must be set to **GitHub Actions**. `_config.yml` sets `baseurl: /blog`, so assets and links must go through the `relative_url` filter.

## License

Prose is CC BY 4.0; site source is MIT. See `LICENSE`.
