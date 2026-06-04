#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
WEEKDAY="${WEEKDAY:-1}"   # 1=Monday in cron
HOUR="${HOUR:-9}"
MINUTE="${MINUTE:-0}"

usage() {
  cat <<'EOF'
Usage: ./install_ecs_cron.sh [--python /path/to/python3] [--weekday 1-7] [--hour 0-23] [--minute 0-59]

This script will:
1) Ensure .venv exists
2) Ensure config.local.json exists
3) Install/refresh a weekly cron job for run_weekly_arxiv_digest.sh

Environment variables:
  PYTHON_BIN  Python executable (default: python3)
  WEEKDAY     Cron weekday (default: 1, Monday)
  HOUR        Cron hour (default: 9)
  MINUTE      Cron minute (default: 0)
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --python)
      PYTHON_BIN="$2"
      shift 2
      ;;
    --weekday)
      WEEKDAY="$2"
      shift 2
      ;;
    --hour)
      HOUR="$2"
      shift 2
      ;;
    --minute)
      MINUTE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python not found: $PYTHON_BIN" >&2
  exit 1
fi

if [[ ! -d "$SCRIPT_DIR/.venv" ]]; then
  "$PYTHON_BIN" -m venv "$SCRIPT_DIR/.venv"
fi

"$SCRIPT_DIR/.venv/bin/python" -m pip install --upgrade pip >/dev/null

if [[ ! -f "$SCRIPT_DIR/config.local.json" ]]; then
  cp "$SCRIPT_DIR/config.example.json" "$SCRIPT_DIR/config.local.json"
  echo "Created config.local.json from template. Please edit it before production use." >&2
fi

mkdir -p "$SCRIPT_DIR/state" "$SCRIPT_DIR/logs"
chmod +x "$SCRIPT_DIR/run_weekly_arxiv_digest.sh"

CRON_LOG="$SCRIPT_DIR/logs/weekly-arxiv-digest.cron.log"
CRON_TAG="# weekly-arxiv-digest-managed"
CRON_CMD="cd $SCRIPT_DIR && PYTHON_BIN=$SCRIPT_DIR/.venv/bin/python $SCRIPT_DIR/run_weekly_arxiv_digest.sh >> $CRON_LOG 2>&1"
CRON_LINE="$MINUTE $HOUR * * $WEEKDAY $CRON_CMD $CRON_TAG"

TMP_CRON="$(mktemp)"
trap 'rm -f "$TMP_CRON"' EXIT

if crontab -l >/dev/null 2>&1; then
  crontab -l | grep -v "${CRON_TAG}" > "$TMP_CRON"
else
  : > "$TMP_CRON"
fi

echo "$CRON_LINE" >> "$TMP_CRON"
crontab "$TMP_CRON"

echo "Installed cron job:" 
echo "$CRON_LINE"

set +e
"$SCRIPT_DIR/.venv/bin/python" "$SCRIPT_DIR/weekly_arxiv_digest.py" --help >/dev/null 2>&1
RC=$?
set -e

if [[ $RC -ne 0 ]]; then
  echo "Warning: runtime self-check failed. Please run manually: $SCRIPT_DIR/run_weekly_arxiv_digest.sh --dry-run" >&2
else
  echo "Runtime self-check passed."
fi

echo "Done. Check cron with: crontab -l"
