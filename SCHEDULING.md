# Scheduling posts

Posts are scheduled by the `date` field in their front matter. Once a post is
approved, it goes into `_posts/YYYY-MM-DD-slug.md` with its figures in
`assets/img/`. `future: false` in `_config.yml` keeps it out of the rendered
site until its date.

## GitHub Actions

`.github/workflows/pages.yml` builds and deploys the blog:

- on every push to `main`
- daily at 00:17 UTC (01:17 or 02:17 Europe/Rome), which reveals future-dated
  posts on their date
- manually via `workflow_dispatch`

The build validates every post in `_posts/` with
`python3 scripts/validate_post.py _posts/*.md`, then builds with
`actions/jekyll-build-pages` and deploys with `actions/deploy-pages`.

Scheduled runs can be delayed under load, so a post may appear a little after
midnight rather than exactly at 00:00. GitHub also disables scheduled workflows
after 60 days of repository inactivity; re-enable the workflow from the Actions
tab if the blog has been dormant.

## Publishing a post

1. Move the approved draft from `drafts/slug.md` to
   `_posts/YYYY-MM-DD-slug.md`. The filename date must match the front matter
   `date`.
2. Move its referenced figures from `assets/drafts/` to `assets/img/` and
   rewrite `/assets/drafts/` links to `/assets/img/`. CI rejects published
   posts that still reference draft assets.
3. Preview locally with `--future` if needed, then push the post and figures
   together to `main`.
4. The post is visible in the public repo immediately, but stays hidden from
   the rendered site until its date.

Keep unpublished or unapproved pieces in `drafts/`; `drafts/` and
`assets/drafts/` are git-ignored.

## Repository configuration

In GitHub, `Gasta88/blog` → Settings → Pages → Build and deployment → Source
must be set to **GitHub Actions**. The old deploy-from-branch source does not
run on a schedule.

## Manual checks

```bash
python3 scripts/validate_post.py _posts/*.md
```

Trigger a deploy manually from the Actions tab or with:

```bash
gh workflow run pages.yml --repo Gasta88/blog
```
