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
HOUR="${PUBLISH_HOUR:-9}"
MINUTE="${PUBLISH_MINUTE:-7}"

usage() {
  cat <<EOF
Usage: $0 [--install|--uninstall|--status|--run-now]

Install (default) a launchd agent that runs $REPO_ROOT/scripts/publish_due.py
daily at ${HOUR}:${MINUTE} local time. Set PUBLISH_HOUR and PUBLISH_MINUTE to
change the schedule.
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

install_schedule() {
  if [[ ! "$HOUR" =~ ^[0-9]{1,2}$ ]] || (( HOUR > 23 )); then
    echo "PUBLISH_HOUR must be 0-23" >&2
    exit 1
  fi
  if [[ ! "$MINUTE" =~ ^[0-9]{1,2}$ ]] || (( MINUTE > 59 )); then
    echo "PUBLISH_MINUTE must be 0-59" >&2
    exit 1
  fi

  local python gh_dir path_value
  python="$(find_python)"
  gh_dir="$(dirname "$(command -v gh 2>/dev/null || echo /usr/local/bin/gh)")"
  path_value="$(dirname "$python"):$gh_dir:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"

  mkdir -p "$PLIST_DIR" "$LOG_DIR"
  sed \
    -e "s|__PYTHON__|$python|g" \
    -e "s|__REPO_ROOT__|$REPO_ROOT|g" \
    -e "s|__PATH__|$path_value|g" \
    -e "s|__HOME__|$HOME|g" \
    -e "s|__LOG_FILE__|$LOG_FILE|g" \
    -e "s|__HOUR__|$HOUR|g" \
    -e "s|__MINUTE__|$MINUTE|g" \
    "$TEMPLATE" > "$PLIST"

  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$PLIST"
  launchctl enable "$DOMAIN/$LABEL"

  echo "Installed $LABEL"
  echo "  repo:  $REPO_ROOT"
  echo "  time:  $(printf '%02d:%02d' "$HOUR" "$MINUTE") local"
  echo "  log:   $LOG_FILE"
  echo "  plist: $PLIST"
}

uninstall_schedule() {
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Uninstalled $LABEL (log left at $LOG_FILE)"
}

status_schedule() {
  if [[ -f "$PLIST" ]]; then
    echo "plist: $PLIST"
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
