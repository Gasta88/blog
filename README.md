# Field Notes

Source for my technical blog, published at <https://gasta88.github.io/blog/>.

The goal is re-learning: writing each piece is how I consolidate how a project's internals actually work. Audience and networking are secondary.

## Stack

- GitHub Pages, built-in Jekyll, plain Markdown
- Repo: `Gasta88/blog` (project Pages, served under `/blog/`)
- URL scheme: `/blog/YYYY/MM/slug/`
- giscus comments via GitHub Discussions
- Feed and sitemap via `jekyll-feed` and `jekyll-sitemap`

## Layout

```
_config.yml          site config (URL, permalink, giscus, plugins)
_layouts/            default, home, post, page
_includes/           head, header, footer, comments
_posts/              published posts (empty until the first draft)
templates/post.md    copyable post skeleton (excluded from the build)
assets/css/style.css hand-written stylesheet
WRITING.md           voice, post-type, linking, and vetting rules
```

## Write a post

1. Copy `templates/post.md` to `_posts/YYYY-MM-DD-slug.md`.
2. Fill the front matter: `title`, `date`, `project`, `type`, `tags`.
3. Read `WRITING.md` first — every post type has one required paragraph.
4. Preview locally (below), then push to `main`.

Future-dated posts are hidden until their date (`future: false`), which is how the December buffer works. To preview them, build with `--future`.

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

Pushing to `main` triggers the built-in GitHub Pages build (Settings → Pages → Deploy from a branch → `main` / `/`). `_config.yml` sets `baseurl: /blog`, so assets and links must go through the `relative_url` filter.

## Comments

giscus is wired in `_includes/comments.html` but hidden until configured:

1. Enable Discussions on `Gasta88/blog`.
2. Install the <https://github.com/apps/giscus> app for the repo.
3. Pick a discussion category (the repo currently uses `General`; a dedicated `Comments` category can be created in the UI later).
4. If the category changes, copy the new `data-repo-id` and `data-category-id` values from <https://giscus.app> into `giscus.repo_id` and `giscus.category_id` in `_config.yml`.

## License

Prose is CC BY 4.0; site source is MIT. See `LICENSE`.
