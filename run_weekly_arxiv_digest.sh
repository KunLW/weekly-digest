#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="${0:A:h}"
CONFIG_FILE="$SCRIPT_DIR/config.local.json"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ -f "$CONFIG_FILE" ]]; then
  exec "$PYTHON_BIN" "$SCRIPT_DIR/weekly_arxiv_digest.py" --config "$CONFIG_FILE" "$@"
else
  exec "$PYTHON_BIN" "$SCRIPT_DIR/weekly_arxiv_digest.py" "$@"
fi