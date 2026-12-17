# Running wifi-connect-headless-rpi

If you missed it, this is how you [install the application](INSTALL.md).

## Running

1. To see help: `./scripts/run.sh -h`
2. To run and exit if there is an active connection: `sudo ./scripts/run.sh`
3. To run and delete any active connections first: `sudo ./scripts/run.sh -d`

   **Warning:** `-d` permanently deletes all saved Wi-Fi profiles. Use only if you are ready to lose the current SSH session and reconnect via the portal (or recover via the SD card).

   **Two Wi-Fi adapters (for example onboard + USB):** by default the onboard (brcmfmac) adapter hosts the hotspot. Use `-i <interface or MAC>` to pick a different one, e.g. `sudo ./scripts/run.sh -i wlan1` or `-i AA:BB:CC:DD:EE:FF`. When more than one adapter is present, the captive portal shows a **Wi-Fi Adapter** dropdown for choosing the adapter that joins your network. If you pick an adapter other than the hotspot one, the hotspot stays up while it connects, the page shows the result (and IP address), and the hotspot closes about 30 seconds after success. The saved connection is bound to that adapter by MAC address, so it keeps using it after a reboot.

4. Look for the `Rpi-<hostname>` hotspot on your phone or laptop. You may have to turn Wi-Fi off and on again to see it. Connect to it (open network).
5. The captive portal should appear, or open `http://192.168.42.1`.
6. Select one of the available Wi-Fi networks, fill in the required security fields and click Connect.
7. The application will exit when it is successfully connected.
8. If the user types an incorrect password, the hotspot is recreated and they can connect to it again to retry.

On Raspberry Pi OS Bookworm and Trixie the tool works with the default NetworkManager stack. No manual switching from dhcpcd is required.

The `@reboot` crontab entry runs `run.sh` **without** `-d`, so a normal reboot does not wipe saved Wi-Fi profiles.
