#!/usr/bin/env bash
# sync-to-pi.sh
# Copy the project to a Raspberry Pi with rsync.
#
# Usage (from your Linux machine, in the project directory):
#
#   ./sync-to-pi.sh                          # uses default host below
#   ./sync-to-pi.sh pi@otherhost.local       # override host
#   ./sync-to-pi.sh pi@otherhost.local /home/pi/wifi-connect-headless-rpi
#
# Default host can be overridden with the PI_HOST environment variable.
# First time: the directory is created on the Pi.
# Later: only changed files are transferred.

set -euo pipefail

# Current Pi (override with PI_HOST=... or as first argument)
DEFAULT_HOST="${PI_HOST:-pi@watersenor01.local}"
REMOTE="${1:-$DEFAULT_HOST}"
REMOTE_PATH="${2:-/home/pi/wifi-connect-headless-rpi}"

# Directory of this script (project root)
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Syncing:"
echo "  from: $ROOT"
echo "  to:   $REMOTE:$REMOTE_PATH"
echo

# Create remote directory if needed
ssh "$REMOTE" "mkdir -p '$REMOTE_PATH'"

# Sync, excluding things we don't need on the Pi
rsync -avz --delete \
  --exclude 'venv/' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.git/' \
  "$ROOT/" "$REMOTE:$REMOTE_PATH/"

echo
echo "Done."
echo "On the Pi you can now:"
echo "  cd $REMOTE_PATH/scripts"
echo "  sudo ./rpi_headless_wifi_install.sh   # first time or when installer changes"
echo "  sudo ./run.sh -d                      # test run"
