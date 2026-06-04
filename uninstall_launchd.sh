#!/bin/zsh

set -euo pipefail

LABEL="com.kunleonwu.weekly-arxiv-digest"
DEST_PLIST="$HOME/Library/LaunchAgents/com.kunleonwu.weekly-arxiv-digest.plist"

launchctl bootout "gui/$UID" "$DEST_PLIST" >/dev/null 2>&1 || true
rm -f "$DEST_PLIST"

echo "Removed $LABEL"