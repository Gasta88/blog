# Scheduling posts

Posts are scheduled by the `date` field in their draft front matter. A local
job runs six times a day and executes `scripts/publish_due.py`, which publishes
drafts whose date is today or earlier.

## What each run does

1. Fetches `origin/main` and removes local drafts whose post is already on
   `main` (and their draft-only figures).
2. Validates every due draft in `drafts/`: required front matter, a real
   `YYYY-MM-DD` date, no placeholder markers/links, and existing figures.
3. For each due draft:
   - creates a `publish/<slug>` branch and PR with the post and only its
     referenced figures
   - moves the post to `_posts/YYYY-MM-DD-<slug>.md`
   - moves figures to `assets/img/` and rewrites `/assets/drafts/` links to
     `/assets/img/`
   - enables PR auto-merge (`squash`) once CI passes
4. Leaves the draft in place until the PR is merged; the next run deletes the
   draft and its draft-only figures once the post is on `main`.

Future-dated drafts are skipped. A due draft with an unresolved
`PLACEHOLDER_*` link or a `# placeholder` date comment is not published and is
reported as an error. CI also validates every post in `_posts/` on a pull
request, so a missing/invalid date fails CI.

Merging to `main` triggers the GitHub Pages build, as before.

## GitHub prerequisites

Configure `Gasta88/blog` once:

- enable **Allow auto-merge** in repo settings
- protect `main` and require the CI **`build`** status check

The script refuses to publish if auto-merge is disabled or the required
`build` check is missing, so a PR cannot merge before CI runs.

## Install the local schedule (macOS)

Requires Python 3, `gh` authenticated (`gh auth status`), and repo access.

```bash
scripts/install_schedule.sh
scripts/install_schedule.sh --status
```

The installer writes `~/Library/LaunchAgents/com.gasta88.blog-publish.plist`
and loads it with `launchd`. It runs at **08:00, 11:00, 14:00, 17:00, 20:00,
and 23:00 local time** (Europe/Rome on this machine) with logs at
`~/Library/Logs/blog-publish.log`. Change the times with:

```bash
PUBLISH_TIMES=09:00,15:00,21:00 scripts/install_schedule.sh
```

Other commands:

```bash
scripts/install_schedule.sh --run-now   # trigger immediately
scripts/install_schedule.sh --uninstall
```

`launchd` runs on the next wake if the Mac is asleep at a scheduled time. If
the Mac is off for a day, the next run catches up any drafts whose date has
passed.

## Run manually

```bash
python3 scripts/validate_post.py _posts/*.md
python3 scripts/publish_due.py --dry-run
python3 scripts/publish_due.py
```

In OpenCode, `/publish-due --dry-run` or `/publish-due` runs the same script.

## Moving to a different computer

The repo contains everything except the generated plist:

1. Clone the repo and install prerequisites (Python 3, `gh`).
2. Run `gh auth login` and check `gh auth status`.
3. Run `scripts/install_schedule.sh`.
4. Verify with `scripts/install_schedule.sh --status` and
   `python3 scripts/publish_due.py --dry-run`.

No machine-specific paths live in tracked files; the installer fills the
current repo path, resolved Python interpreter, `gh` directory, and log path
when it generates the LaunchAgent.

## Linux alternative

Use a cron entry or systemd timer that runs the same command from the repo
root:

```cron
0 8,11,14,17,20,23 * * * cd /path/to/blog && /usr/bin/python3 scripts/publish_due.py >> "$HOME/blog-publish.log" 2>&1
```
