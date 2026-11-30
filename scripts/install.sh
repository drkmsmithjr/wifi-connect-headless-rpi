#!/usr/bin/env bash

# Lightweight install (assumes NetworkManager is already present / will be
# installed by the headless installer). Useful for development or when
# NetworkManager is already the active network manager.

set -e

if [[ "$OSTYPE" != "linux"* ]]; then
    echo "ERROR: This application only runs on Linux."
    exit 1
fi

TOPDIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
TOPDIR+="/.."
cd "$TOPDIR"

echo "Installing python3-pip, python3-venv and D-Bus support..."
apt-get update -y
apt-get install -y python3-pip python3-venv python3-dbus python3-gi

# dnsmasq binary (captive portal)
apt-get install -y dnsmasq || apt-get install -y dnsmasq-base
systemctl disable --now dnsmasq 2>/dev/null || true

rm -rf "$TOPDIR/venv"
echo "Creating virtual environment..."
python3 -m venv --system-site-packages "$TOPDIR/venv"

# shellcheck source=/dev/null
source "$TOPDIR/venv/bin/activate"
pip3 install --upgrade pip
pip3 install -r "$TOPDIR/config/requirements.txt"
deactivate

echo "Done."
echo "Run with: sudo ./scripts/run.sh"
