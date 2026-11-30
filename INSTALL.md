# Installing wifi-connect-headless-rpi

## NOTE: This application only installs and runs on Linux (Raspberry Pi OS).

Supported Raspberry Pi OS releases:
- Bullseye (11)
- Bookworm (12)
- Trixie (13) and later

On Bookworm and Trixie, NetworkManager is already the default networking stack. The installer detects this and does not force the old dhcpcd path. It uses the Debian `python3-networkmanager` package (not the unpatched PyPI 2.2) and applies a small loopback-device fix so hotspot activation works.

### 1. Flash the SD card (Raspberry Pi Imager)

- Choose Raspberry Pi OS (Bookworm or Trixie).
- In Imager advanced settings:
  - Set a hostname
  - Enable SSH
  - Set username and password
  - Configure Wi-Fi (SSID, password, country) so you can SSH in the first time
- Write the image and boot the Pi.

### 2. SSH in

```bash
ssh pi@<hostname>.local
# or: ssh pi@<ip-address>
```

### 3. Get the code

```bash
sudo apt-get update
sudo apt-get install -y git
git clone https://github.com/drkmsmithjr/wifi-connect-headless-rpi.git
cd wifi-connect-headless-rpi/scripts
chmod +x *.sh
```

### 4. Run the installer

```bash
sudo ./rpi_headless_wifi_install.sh
```

The script will:
- Confirm the OS
- Ensure NetworkManager is installed and enabled
- Install dnsmasq (and mask the system service; our code starts its own)
- Install Debian's python3-networkmanager and create a venv with `--system-site-packages`
- Patch NetworkManager.py for the loopback device type if needed
- Add an `@reboot` crontab entry so the tool starts automatically

It does **not** delete existing Wi-Fi profiles. On Bookworm/Trixie it is safe to run over an existing Wi-Fi SSH session.

### 5. Reboot (or test manually)

```bash
sudo reboot
```

After reboot:
- If the Pi already has a working Wi-Fi connection, `run.sh` sees internet and exits.
- If there is no usable Wi-Fi, it starts the hotspot `Rpi-<hostname>` and the captive portal at `http://192.168.42.1`.

More info is in the [RUN.md](RUN.md) file.
