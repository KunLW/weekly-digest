#!/bin/zsh

set -euo pipefail

SCRIPT_DIR="${0:A:h}"
LABEL="com.kunleonwu.weekly-arxiv-digest"
SOURCE_PLIST="$SCRIPT_DIR/launchd/com.kunleonwu.weekly-arxiv-digest.plist"
DEST_DIR="$HOME/Library/LaunchAgents"
DEST_PLIST="$DEST_DIR/com.kunleonwu.weekly-arxiv-digest.plist"

mkdir -p "$DEST_DIR"
cp "$SOURCE_PLIST" "$DEST_PLIST"

launchctl bootout "gui/$UID" "$DEST_PLIST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$UID" "$DEST_PLIST"
launchctl enable "gui/$UID/$LABEL" >/dev/null 2>&1 || true
launchctl kickstart -k "gui/$UID/$LABEL"

echo "Installed and started $LABEL"