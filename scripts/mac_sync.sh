#!/bin/sh
set -eu
RCLONE=$1
CONFIG=$2
REMOTE=$3
DEST=$4
LOCK=$5
if ! mkdir "$LOCK" 2>/dev/null; then exit 0; fi
trap 'rmdir "$LOCK"' EXIT HUP INT TERM
mkdir -p "$DEST"
"$RCLONE" --config "$CONFIG" copy "$REMOTE" "$DEST" --ignore-existing --exclude '/Inbox/**' --exclude '/state/**' --exclude '/tmp/**' --exclude '*.partial' --exclude '*.sqlite*' --exclude 'rclone.conf' --retries 3
