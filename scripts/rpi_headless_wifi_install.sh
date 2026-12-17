#!/usr/bin/env bash

# Install wifi-connect-headless-rpi on modern Raspberry Pi OS
# Supports Bullseye (11), Bookworm (12), Trixie (13) and later.
# On Bookworm+ NetworkManager is already the default networking stack.

set -e

# Absolute path to the directory holding this script. Captured up front
# because the functions below cd around, which breaks a relative $0.
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

echo "wifi-connect-headless-rpi installer"
echo "Supports Raspberry Pi OS Bullseye / Bookworm / Trixie (and later)."

# ---------------------------------------------------------------------------
check_os() {
    if [[ "$OSTYPE" != "linux"* ]]; then
        echo "ERROR: This application only runs on Linux."
        exit 1
    fi

    if [ -f /etc/os-release ]; then
        # shellcheck source=/dev/null
        . /etc/os-release
        echo "Detected: ${PRETTY_NAME:-unknown}"
        echo "Codename: ${VERSION_CODENAME:-unknown}  Version: ${VERSION_ID:-unknown}"

        # Soft check – warn on non-Debian / non-Raspbian but continue
        case "${ID:-}" in
            raspbian|debian|ubuntu)
                ;;
            *)
                echo "WARNING: Unrecognised distribution (ID=${ID:-unknown}). Continuing anyway."
                ;;
        esac
    else
        echo "WARNING: /etc/os-release not found. Continuing."
    fi
}

# ---------------------------------------------------------------------------
install_network_manager() {
    echo "Updating package lists..."
    apt-get update -y

    echo "Installing NetworkManager (and related tools)..."
    apt-get install -y network-manager

    echo "Enabling NetworkManager..."
    systemctl enable NetworkManager || true

    # On Bullseye dhcpcd is the default; on Bookworm+ it is usually not used.
    # Only disable it if the service exists.
    if systemctl list-unit-files | grep -q '^dhcpcd.service'; then
        echo "Disabling legacy dhcpcd service (if present)..."
        systemctl disable dhcpcd || true
        systemctl stop dhcpcd || true
    else
        echo "dhcpcd service not present (normal on Bookworm/Trixie)."
    fi

    # dnsmasq is required for the captive-portal DHCP/DNS redirect.
    # Install the package but prevent the system service from starting,
    # because our Python code launches its own controlled instance.
    echo "Installing dnsmasq..."
    apt-get install -y dnsmasq || apt-get install -y dnsmasq-base
    systemctl disable --now dnsmasq 2>/dev/null || true
    systemctl mask dnsmasq 2>/dev/null || true

    # Python D-Bus bindings needed by python-networkmanager
    echo "Installing Python D-Bus support..."
    apt-get install -y python3-dbus python3-gi || true
}

# ---------------------------------------------------------------------------
install_python_venv() {
    # The top of the source tree is the parent of the scripts dir
    TOPDIR="$( cd "$SCRIPT_DIR/.." && pwd )"
    cd "$TOPDIR"

    echo "Installing python3-pip, python3-venv, and python3-networkmanager..."
    # python3-networkmanager from Debian has the Bookworm/Trixie patches
    # (missing ipv4.dns key, loopback device type, etc.) that the raw
    # pip 2.2 package does not.
    apt-get install -y python3-pip python3-venv python3-networkmanager

    echo "Checking python3 and pip3..."
    command -v python3 >/dev/null || { echo "ERROR: python3 missing"; exit 1; }
    command -v pip3 >/dev/null || { echo "ERROR: pip3 missing"; exit 1; }

    # Remove any existing virtual environment
    rm -rf "$TOPDIR/venv"

    # Create venv with system-site-packages so the patched system
    # NetworkManager bindings (and dbus/gi) are visible.
    echo "Creating Python virtual environment (with system site packages)..."
    python3 -m venv --system-site-packages "$TOPDIR/venv"

    # shellcheck source=/dev/null
    source "$TOPDIR/venv/bin/activate"

    # Do NOT pip-install python-networkmanager — the Debian package is the
    # patched one. requirements.txt is kept for documentation only.
    echo "Using system python3-networkmanager (patched for modern NetworkManager)."

    deactivate

    # Bookworm's python3-networkmanager (2.2-2) still lacks NM_DEVICE_TYPE_LOOPBACK.
    # GetDevices() then crashes with KeyError on dbus.UInt32(32). Apply the fix if needed.
    patch_networkmanager_loopback

    echo "Python environment ready."
}

# ---------------------------------------------------------------------------
# Ensure NetworkManager.py understands device type 32 (loopback).
# Idempotent: does nothing if the constant is already present.
patch_networkmanager_loopback() {
    local nm_py=""
    for candidate in \
        /usr/lib/python3/dist-packages/NetworkManager.py \
        /usr/lib/python3/dist-packages/NetworkManager/__init__.py
    do
        if [[ -f "$candidate" ]]; then
            nm_py="$candidate"
            break
        fi
    done

    if [[ -z "$nm_py" ]]; then
        echo "WARNING: Could not find system NetworkManager.py to patch."
        return 0
    fi

    if grep -q 'NM_DEVICE_TYPE_LOOPBACK' "$nm_py"; then
        echo "NetworkManager.py already has loopback device support."
        return 0
    fi

    echo "Patching $nm_py for loopback device type (32)..."

    # Add the constant after NM_DEVICE_TYPE_VRF
    sed -i 's/NM_DEVICE_TYPE_VRF = 31/NM_DEVICE_TYPE_VRF = 31\nNM_DEVICE_TYPE_LOOPBACK = 32/' "$nm_py"

    # Map it in device_class so GetDevices() does not crash
    sed -i 's/NM_DEVICE_TYPE_VRF: Vrf,/NM_DEVICE_TYPE_VRF: Vrf,\n        NM_DEVICE_TYPE_LOOPBACK: Generic,/' "$nm_py"

    echo "Loopback patch applied."
}

# ---------------------------------------------------------------------------
install_crontab() {
    TOPDIR="$( cd "$SCRIPT_DIR/.." && pwd )"

    tmpfile=$(mktemp)

    # Read current crontab (may be empty)
    crontab -l > "$tmpfile" 2>/dev/null || true

    if ! grep -q 'scripts/run.sh' "$tmpfile"; then
        echo "Adding @reboot entry to crontab..."
        # Give the system a few seconds after boot for NetworkManager to settle
        echo "@reboot sleep 15 && $TOPDIR/scripts/run.sh" >> "$tmpfile"
        crontab "$tmpfile"
        echo "Crontab updated."
    else
        echo "Crontab already contains run.sh entry."
    fi

    rm -f "$tmpfile"
}

# ---------------------------------------------------------------------------
# Main
check_os
install_network_manager
install_python_venv
install_crontab

echo ""
echo "Done."
echo "Reboot the Raspberry Pi. After reboot look for the Wi-Fi network:"
echo "  Rpi-$(hostname)"
echo "Connect to it and the captive portal should appear (default IP 192.168.42.1)."
echo ""
echo "Manual run (if already connected):  sudo ./scripts/run.sh"
echo "Force delete existing Wi-Fi first:  sudo ./scripts/run.sh -d"
