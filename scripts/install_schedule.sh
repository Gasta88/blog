#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.gasta88.blog-publish"
TEMPLATE="$REPO_ROOT/scripts/com.gasta88.blog-publish.plist.template"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST="$PLIST_DIR/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs"
LOG_FILE="$LOG_DIR/blog-publish.log"
DOMAIN="gui/$(id -u)"
PUBLISH_TIMES="${PUBLISH_TIMES:-08:00,11:00,14:00,17:00,20:00,23:00}"

usage() {
  cat <<EOF
Usage: $0 [--install|--uninstall|--status|--run-now]

Install (default) a launchd agent that runs $REPO_ROOT/scripts/publish_due.py
at ${PUBLISH_TIMES} local time. Set PUBLISH_TIMES to a comma-separated list
of HH:MM times to change the schedule.
EOF
}

find_python() {
  local candidate
  candidate="$(command -v python3 || true)"
  if [[ -z "$candidate" ]]; then
    echo "python3 not found on PATH" >&2
    exit 1
  fi
  # Resolve pyenv/nix shims to the real interpreter so launchd does not need
  # the shell initialization those shims depend on.
  "$candidate" -c 'import sys; print(sys.executable)'
}

validate_times() {
  local entry hour minute
  IFS=',' read -ra entries <<< "$PUBLISH_TIMES"
  if (( ${#entries[@]} == 0 )); then
    echo "PUBLISH_TIMES must contain at least one HH:MM time" >&2
    exit 1
  fi
  for entry in "${entries[@]}"; do
    if [[ ! "$entry" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]]; then
      echo "PUBLISH_TIMES entries must use HH:MM format (00:00-23:59): $entry" >&2
      exit 1
    fi
  done
}

write_calendar_intervals() {
  local output_file="$1" entry hour minute
  IFS=',' read -ra entries <<< "$PUBLISH_TIMES"
  : > "$output_file"
  for entry in "${entries[@]}"; do
    hour="${entry%%:*}"
    minute="${entry##*:}"
    cat >> "$output_file" <<EOF
    <dict>
      <key>Hour</key>
      <integer>$((10#$hour))</integer>
      <key>Minute</key>
      <integer>$((10#$minute))</integer>
    </dict>
EOF
  done
}

install_schedule() {
  validate_times

  local python gh_dir path_value intervals_file
  python="$(find_python)"
  gh_dir="$(dirname "$(command -v gh 2>/dev/null || echo /usr/local/bin/gh)")"
  path_value="$(dirname "$python"):$gh_dir:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  intervals_file="$(mktemp)"
  trap 'rm -f "$intervals_file"' RETURN
  write_calendar_intervals "$intervals_file"

  mkdir -p "$PLIST_DIR" "$LOG_DIR"
  sed \
    -e "s|__PYTHON__|$python|g" \
    -e "s|__REPO_ROOT__|$REPO_ROOT|g" \
    -e "s|__PATH__|$path_value|g" \
    -e "s|__HOME__|$HOME|g" \
    -e "s|__LOG_FILE__|$LOG_FILE|g" \
    "$TEMPLATE" | awk -v intervals_file="$intervals_file" '
      BEGIN {
        while ((getline line < intervals_file) > 0) {
          intervals = intervals line ORS
        }
        close(intervals_file)
      }
      /__CALENDAR_INTERVALS__/ {
        printf "%s", intervals
        next
      }
      { print }
    ' > "$PLIST"

  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$PLIST"
  launchctl enable "$DOMAIN/$LABEL"

  echo "Installed $LABEL"
  echo "  repo:  $REPO_ROOT"
  echo "  times: $PUBLISH_TIMES local"
  echo "  log:   $LOG_FILE"
  echo "  plist: $PLIST"
}

uninstall_schedule() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Uninstalled $LABEL (log left at $LOG_FILE)"
}

installed_schedule() {
  local schedule_json
  schedule_json="$(plutil -extract StartCalendarInterval json -o - "$PLIST")"
  python3 -c '
import json
import sys

entries = json.loads(sys.argv[1])
if isinstance(entries, dict):
    entries = [entries]
print(", ".join("%02d:%02d" % (entry["Hour"], entry["Minute"]) for entry in entries))
' "$schedule_json"
}

status_schedule() {
  if [[ -f "$PLIST" ]]; then
    echo "plist: $PLIST"
    echo "times: $(installed_schedule)"
  else
    echo "plist: not installed"
  fi
  if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    echo "agent: loaded"
    launchctl print "$DOMAIN/$LABEL" | grep -E 'state =|last exit code|runs =' || true
  else
    echo "agent: not loaded"
  fi
  if [[ -f "$LOG_FILE" ]]; then
    echo "log: $LOG_FILE"
  else
    echo "log: $LOG_FILE (not created yet)"
  fi
}

run_now() {
  if ! launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    echo "$LABEL is not loaded; run $0 --install first" >&2
    exit 1
  fi
  launchctl kickstart -k "$DOMAIN/$LABEL"
  echo "Started $LABEL; see $LOG_FILE"
}

case "${1:---install}" in
  --install) install_schedule ;;
  --uninstall) uninstall_schedule ;;
  --status) status_schedule ;;
  --run-now) run_now ;;
  -h|--help) usage ;;
  *) usage >&2; exit 2 ;;
esac
