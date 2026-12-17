# Start a local hotspot using NetworkManager.

# You must use https://developer.gnome.org/NetworkManager/1.2/spec.html
# to see the DBUS API that the python-NetworkManager module is communicating
# over (the module documentation is scant).

import NetworkManager
import dbus
import uuid, os, sys, time, socket, subprocess

# This is needed to work with NetworkManager 1.30.6 and python-networkmanager 2.2      
from dbus.mainloop.glib import DBusGMainLoop
DBusGMainLoop(set_as_default = True)

HOTSPOT_CONNECTION_NAME = 'hotspot'
GENERIC_CONNECTION_NAME = 'python-wifi-connect'

# MAC address (upper case, AA:BB:...) of the Wi-Fi adapter that hosts the
# hotspot. Set by select_ap_device(). Client connections are bound to an
# adapter by MAC too, because wlan0/wlan1 names can swap between boots.
AP_MAC = None


#------------------------------------------------------------------------------
# Wi-Fi adapter helpers.

# Permanent MAC of a device (this is what a NetworkManager profile's
# 802-11-wireless.mac-address matches against), upper case.
def _dev_mac(dev):
    for attr in ('PermHwAddress', 'HwAddress'):
        try:
            value = getattr(dev, attr)
            if value:
                return str(value).upper()
        except Exception:
            pass
    return ''


# All NetworkManager Wi-Fi device objects.
def get_wifi_devices():
    devs = []
    for dev in NetworkManager.NetworkManager.GetDevices():
        try:
            if dev.DeviceType == NetworkManager.NM_DEVICE_TYPE_WIFI:
                devs.append(dev)
        except Exception:
            continue
    return devs


# Find a Wi-Fi device by MAC. With no MAC, returns the first Wi-Fi device.
# Returns None when nothing matches.
def find_wifi_device(mac=None):
    devs = get_wifi_devices()
    if mac:
        for dev in devs:
            if _dev_mac(dev) == mac.upper():
                return dev
        return None
    return devs[0] if devs else None


# List of dicts describing each Wi-Fi adapter, for the UI.
def describe_wifi_devices():
    out = []
    for dev in get_wifi_devices():
        mac = _dev_mac(dev)
        try:
            driver = str(dev.Driver or '')
        except Exception:
            driver = ''
        out.append({'iface': str(dev.Interface), 'mac': mac,
                    'driver': driver, 'is_ap': bool(AP_MAC) and mac == AP_MAC})
    out.sort(key=lambda d: d['iface'])
    return out


# Pick the adapter that hosts the hotspot. spec is an interface name or MAC
# (case-insensitive); when None the onboard (brcmfmac) adapter is used, else
# the first adapter. Returns the device, or None (message printed) on error.
def select_ap_device(spec=None):
    global AP_MAC
    devs = sorted(get_wifi_devices(), key=lambda d: str(d.Interface))
    if not devs:
        print('Error: no Wi-Fi adapter found.')
        return None

    chosen = None
    if spec:
        wanted = spec.strip().upper()
        for dev in devs:
            if str(dev.Interface).upper() == wanted or _dev_mac(dev) == wanted:
                chosen = dev
                break
        if chosen is None:
            print(f'Error: hotspot adapter "{spec}" not found. Available: '
                  f'{[(str(d.Interface), _dev_mac(d)) for d in devs]}')
            return None

    if chosen is None:
        for dev in devs:
            if str(dev.Driver or '').startswith('brcmfmac'):
                chosen = dev
                break
    if chosen is None:
        chosen = devs[0]

    AP_MAC = _dev_mac(chosen)
    print(f'Hotspot adapter: {chosen.Interface} ({AP_MAC})')
    return chosen


# Interface name (e.g. wlan0) of the hotspot adapter right now.
def get_ap_interface():
    dev = find_wifi_device(AP_MAC) if AP_MAC else find_wifi_device()
    if dev is not None:
        return str(dev.Interface)
    return 'wlan0'


# Current IPv4 address of an adapter, or '' if unknown.
def get_device_ip(mac):
    try:
        dev = find_wifi_device(mac)
        cfg = dev.Ip4Config
        try:
            return str(cfg.Addresses[0][0])
        except Exception:
            return str(cfg.AddressData[0]['address'])
    except Exception:
        return ''


# Find a saved connection by UUID.
def _find_connection(uuid_str):
    for c in NetworkManager.Settings.ListConnections():
        try:
            if c.GetSettings()['connection'].get('uuid') == uuid_str:
                return c
        except Exception:
            continue
    return None


# AddConnection, optionally binding the profile to an adapter by MAC.
# python-networkmanager versions differ in whether they convert a MAC string
# to the D-Bus byte array NetworkManager wants, so try the string first and
# then an explicit byte array.
def _add_connection(conn_dict, mac=None):
    if not mac:
        NetworkManager.Settings.AddConnection(conn_dict)
        return
    forms = [mac,
             dbus.Array([dbus.Byte(int(x, 16)) for x in mac.split(':')],
                        signature='y')]
    last = None
    for form in forms:
        conn_dict['802-11-wireless']['mac-address'] = form
        try:
            NetworkManager.Settings.AddConnection(conn_dict)
            return
        except Exception as e:
            last = e
    raise last


#------------------------------------------------------------------------------
# Returns True if we are connected to the internet, False otherwise.
def have_active_internet_connection(host="8.8.8.8", port=53, timeout=2):
   """
   Host: 8.8.8.8 (google-public-dns-a.google.com)
   OpenPort: 53/tcp
   Service: domain (DNS/TCP)
   """
   try:
     socket.setdefaulttimeout(timeout)
     socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((host, port))
     return True
   except Exception as e:
     #print(f"Exception: {e}")
     return False


#------------------------------------------------------------------------------
# Remove ALL wifi connections - to start clean or before running the hotspot.
def delete_all_wifi_connections():
    # Get all known connections
    connections = NetworkManager.Settings.ListConnections()

    # Delete the '802-11-wireless' connections
    for connection in connections:
        if connection.GetSettings()["connection"]["type"] == "802-11-wireless":
            print("Deleting connection "
                + connection.GetSettings()["connection"]["id"]
            )
            connection.Delete()
    time.sleep(2)


#------------------------------------------------------------------------------
# Stop and delete the hotspot.
# Returns True for success or False (for hotspot not found or error).
def stop_hotspot():
    return stop_connection(HOTSPOT_CONNECTION_NAME)


#------------------------------------------------------------------------------
# Generic connection stopper / deleter.
def stop_connection(conn_name=GENERIC_CONNECTION_NAME):
    # Delete the named connection (used for the hotspot). Do not wipe
    # older python-wifi-connect profiles; a later attempt may use one.
    try:
        connections = NetworkManager.Settings.ListConnections()
        connections = dict([(x.GetSettings()['connection']['id'], x) for x in connections])
        conn = connections[conn_name]
        conn.Delete()
        time.sleep(2)
        return True
    except Exception as e:
        #print(f'stop_connection error {e}')
        return False


#------------------------------------------------------------------------------
# Return a list of available SSIDs and their security type, 
# or [] for none available or error.
# mac: only scan results from the adapter with this MAC (default: all).
# rescan_if_empty: ask the adapter to scan if it has no results yet (not
# usable on the adapter that is currently running the hotspot).
def get_list_of_access_points(mac=None, rescan_if_empty=False):
    # bit flags we use when decoding what we get back from NetMan for each AP
    NM_SECURITY_NONE       = 0x0
    NM_SECURITY_WEP        = 0x1
    NM_SECURITY_WPA        = 0x2
    NM_SECURITY_WPA2       = 0x4
    NM_SECURITY_ENTERPRISE = 0x8
   
    

    ssids = [] # list we return

    for dev in get_wifi_devices():
        if mac and _dev_mac(dev) != mac.upper():
            continue
        aps = dev.GetAccessPoints()
        if rescan_if_empty and len(aps) == 0:
            try:
                dev.RequestScan({})
                time.sleep(4)
                aps = dev.GetAccessPoints()
            except Exception as e:
                print(f'Scan request failed on {dev.Interface}: {e}')
        for ap in aps:

            # Get Flags, WpaFlags and RsnFlags, all are bit OR'd combinations 
            # of the NM_802_11_AP_SEC_* bit flags.
            # https://developer.gnome.org/NetworkManager/1.2/nm-dbus-types.html#NM80211ApSecurityFlags

            security = NM_SECURITY_NONE

            # Based on a subset of the flag settings we can determine which
            # type of security this AP uses.  
            # We can also determine what input we need from the user to connect to
            # any given AP (required for our dynamic UI form).
            if ap.Flags & NetworkManager.NM_802_11_AP_FLAGS_PRIVACY and \
                    ap.WpaFlags == NetworkManager.NM_802_11_AP_SEC_NONE and \
                    ap.RsnFlags == NetworkManager.NM_802_11_AP_SEC_NONE:
                security = NM_SECURITY_WEP

            if ap.WpaFlags != NetworkManager.NM_802_11_AP_SEC_NONE:
                security = NM_SECURITY_WPA

            if ap.RsnFlags != NetworkManager.NM_802_11_AP_SEC_NONE:
                security = NM_SECURITY_WPA2

            if ap.WpaFlags & NetworkManager.NM_802_11_AP_SEC_KEY_MGMT_802_1X or \
                    ap.RsnFlags & NetworkManager.NM_802_11_AP_SEC_KEY_MGMT_802_1X:
                security = NM_SECURITY_ENTERPRISE

            #print(f'{ap.Ssid:15} Flags=0x{ap.Flags:X} WpaFlags=0x{ap.WpaFlags:X} RsnFlags=0x{ap.RsnFlags:X}')

            # Decode our flag into a display string
            security_str = ''
            if security == NM_SECURITY_NONE:
                security_str = 'NONE'
    
            if security & NM_SECURITY_WEP:
                security_str = 'WEP'
    
            if security & NM_SECURITY_WPA:
                security_str = 'WPA'
    
            if security & NM_SECURITY_WPA2:
                security_str = 'WPA2'
    
            if security & NM_SECURITY_ENTERPRISE:
                security_str = 'ENTERPRISE'

            entry = {"ssid": ap.Ssid, "security": security_str}

            # Don't add duplicates to the list, issue #8
            if ssids.__contains__(entry):
                continue

            # Don't add other PFC's to the list!
            if ap.Ssid.startswith('Rpi-'+os.uname()[1]):
                continue

            ssids.append(entry)

    # always add a hidden place holder
    ssids.append({"ssid": "Enter a hidden WiFi name", "security": "HIDDEN"})

    print(f'Available SSIDs: {ssids}')
    return ssids


#------------------------------------------------------------------------------
# Get hotspot SSID name.
def get_hotspot_SSID():
    return 'Rpi-'+os.uname()[1]


#------------------------------------------------------------------------------
# Start a local hotspot on the wifi interface.
# Returns True for success, False for error.
def start_hotspot():
    return connect_to_AP(CONN_TYPE_HOTSPOT, HOTSPOT_CONNECTION_NAME, \
            get_hotspot_SSID())


#------------------------------------------------------------------------------
# Supported connection types for the function below.
CONN_TYPE_HOTSPOT        = 'hotspot'
CONN_TYPE_SEC_NONE       = 'NONE' # MIT
CONN_TYPE_SEC_PASSWORD   = 'PASSWORD' # WPA, WPA2 and WEP
CONN_TYPE_SEC_ENTERPRISE = 'ENTERPRISE' # MIT SECURE


#------------------------------------------------------------------------------
# Generic connect to the user selected AP function.
# Returns True for success, or False.
# client_mac: MAC of the adapter to connect on (client connections only).
def connect_to_AP(conn_type=None, conn_name=GENERIC_CONNECTION_NAME, \
        ssid=None, username=None, password=None, client_mac=None):

    #print(f"connect_to_AP conn_type={conn_type} conn_name={conn_name} ssid={ssid} username={username} password={password}")

    if conn_type is None or ssid is None:
        print(f'connect_to_AP() Error: Missing args conn_type or ssid')
        return False

    try:
        # Open AP used for the captive portal.
        # ipv4.method=manual + external dnsmasq is intentional (captive-portal
        # redirect). Avoid the legacy 'addresses' field and ipv6 auto, which
        # can cause activation problems on NetworkManager in Bookworm/Trixie.
        hotspot_dict = {
            '802-11-wireless': {'band': 'bg',
                                'mode': 'ap',
                                'ssid': ssid},
            'connection': {'autoconnect': False,
                           'id': conn_name,
                           'interface-name': get_ap_interface(),
                           'type': '802-11-wireless',
                           'uuid': str(uuid.uuid4())},
            'ipv4': {'address-data':
                        [{'address': '192.168.42.1', 'prefix': 24}],
                     'method': 'manual'},
            'ipv6': {'method': 'ignore'}
        }

#debugrob: is this realy a generic ENTERPRISE config, need another?
#debugrob: how do we handle connecting to a captured portal?

        # This is what we use for "MIT SECURE" network.
        enterprise_dict = {
            '802-11-wireless': {'mode': 'infrastructure',
                                'security': '802-11-wireless-security',
                                'ssid': ssid},
            '802-11-wireless-security': 
                {'auth-alg': 'open', 'key-mgmt': 'wpa-eap'},
            '802-1x': {'eap': ['peap'],
                       'identity': username,
                       'password': password,
                       'phase2-auth': 'mschapv2'},
            'connection': {'id': conn_name,
                           'autoconnect': False,
                           'type': '802-11-wireless',
                           'uuid': str(uuid.uuid4())},
            'ipv4': {'method': 'auto'},
            'ipv6': {'method': 'auto'}
        }

        # No auth, 'open' connection.
        none_dict = {
            '802-11-wireless': {'mode': 'infrastructure',
                                'ssid': ssid},
            'connection': {'id': conn_name,
                           'autoconnect': False,
                           'type': '802-11-wireless',
                           'uuid': str(uuid.uuid4())},
            'ipv4': {'method': 'auto'},
            'ipv6': {'method': 'auto'}
        }

        # Hidden, WEP, WPA, WPA2, password required.
        # autoconnect=False so NetworkManager does not also start this profile
        # on its own and cancel the activation we request below.
        # Restrict to plain WPA-PSK. On the Pi Zero W (BCM43430) NetworkManager
        # otherwise adds WPA-PSK-SHA256 and FT-PSK, and the chip drops the
        # association before the 4-way handshake.
        passwd_dict = {
            '802-11-wireless': {'mode': 'infrastructure',
                                'security': '802-11-wireless-security',
                                'ssid': ssid},
            '802-11-wireless-security':
                {'key-mgmt': 'wpa-psk',
                 'psk': password,
                 'proto': ['rsn'],
                 'pairwise': ['ccmp'],
                 'group': ['ccmp'],
                 'pmf': 1},
            'connection': {'id': conn_name,
                        'autoconnect': False,
                        'type': '802-11-wireless',
                        'uuid': str(uuid.uuid4())},
            'ipv4': {'method': 'auto'},
            'ipv6': {'method': 'auto'}
        }

        conn_dict = None
        conn_str = ''
        if conn_type == CONN_TYPE_HOTSPOT:
            conn_dict = hotspot_dict
            conn_str = 'HOTSPOT'

        if conn_type == CONN_TYPE_SEC_NONE:
            conn_dict = none_dict 
            conn_str = 'OPEN'

        if conn_type == CONN_TYPE_SEC_PASSWORD:
            conn_dict = passwd_dict 
            conn_str = 'WEP/WPA/WPA2'

        if conn_type == CONN_TYPE_SEC_ENTERPRISE:
            conn_dict = enterprise_dict 
            conn_str = 'ENTERPRISE'

        if conn_dict is None:
            print(f'connect_to_AP() Error: Invalid conn_type="{conn_type}"')
            return False

        #print(f"new connection {conn_dict} type={conn_str}")

        # Stop leftover client profiles from auto-activating and cancelling us.
        if conn_type != CONN_TYPE_HOTSPOT:
            try:
                for old in NetworkManager.Settings.ListConnections():
                    settings = old.GetSettings()
                    if settings.get('connection', {}).get('id') == conn_name:
                        settings = old.GetSettings()
                        settings['connection']['autoconnect'] = False
                        old.Update(settings)
            except Exception as e:
                print(f'Could not disable autoconnect on old profiles: {e}')

        # Pick the adapter: the hotspot adapter for the hotspot, otherwise
        # the requested client adapter (default: the hotspot adapter).
        if conn_type == CONN_TYPE_HOTSPOT:
            target_mac = AP_MAC
        else:
            target_mac = client_mac or AP_MAC
        same_as_ap = (not AP_MAC) or (not target_mac) or \
                     (target_mac.upper() == AP_MAC)

        dev = find_wifi_device(target_mac)
        if dev is None:
            print(f"connect_to_AP() Error: Wi-Fi adapter {target_mac} not found.")
            return False
        target_mac = _dev_mac(dev)
        try:
            driver = str(dev.Driver or '')
        except Exception:
            driver = ''
        print(f'Using adapter {dev.Interface} ({target_mac}, driver={driver}) '
              f'for {conn_str}.')

        # Client profiles are bound to the adapter by MAC.
        conn_uuid = conn_dict['connection']['uuid']
        _add_connection(conn_dict,
                        None if conn_type == CONN_TYPE_HOTSPOT else target_mac)
        print(f"Added connection {conn_name} of type {conn_str}")

        conn = _find_connection(conn_uuid)
        if conn is None:
            print(f'Connection {conn_name} not found after adding it.')
            return False

        # Only when the client shares the (single, onboard Broadcom) adapter
        # with the hotspot do we have to tear everything down: the hotspot
        # is already deleted. Stop the holders, reload the Broadcom driver,
        # then activate the client profile. Always bring NetworkManager and
        # the radio back. With a separate client adapter none of this is
        # needed (and it would take the hotspot down), so just activate.
        if conn_type != CONN_TYPE_HOTSPOT and same_as_ap and \
                driver.startswith('brcmfmac'):
            try:
                print('Turning Wi-Fi radio off...')
                rc = subprocess.call(['nmcli', 'radio', 'wifi', 'off'])
                print(f'  nmcli radio wifi off returned {rc}')
                print('Stopping NetworkManager and wpa_supplicant...')
                subprocess.call(['systemctl', 'stop', 'NetworkManager'])
                subprocess.call(['killall', 'wpa_supplicant'])
                time.sleep(1)
                print('Reloading brcmfmac...')
                # Zero 2 W holds the driver with brcmfmac_wcc; Zero W uses
                # brcmfmac_cyw. Unload both so either board can reload.
                rc = subprocess.call(['modprobe', '-r', 'brcmfmac_wcc', 'brcmfmac_cyw', 'brcmfmac'])
                print(f'  modprobe -r brcmfmac_wcc brcmfmac_cyw brcmfmac returned {rc}')
                time.sleep(2)
                rc = subprocess.call(['modprobe', 'brcmfmac'])
                print(f'  modprobe brcmfmac returned {rc}')
            finally:
                print('Starting NetworkManager...')
                subprocess.call(['systemctl', 'start', 'NetworkManager'])
                time.sleep(2)
                print('Turning Wi-Fi radio on...')
                rc = subprocess.call(['nmcli', 'radio', 'wifi', 'on'])
                print(f'  nmcli radio wifi on returned {rc}')

            print(f'Waiting for adapter {target_mac} to become available...')
            for _ in range(30):
                dev = find_wifi_device(target_mac)
                if dev is None:
                    print('  adapter not listed yet')
                    time.sleep(1)
                    continue
                print(f'  radio state={dev.State}')
                # 20 = unavailable, 10 = unmanaged. 30 = disconnected and ready.
                if dev.State not in (
                        NetworkManager.NM_DEVICE_STATE_UNAVAILABLE,
                        NetworkManager.NM_DEVICE_STATE_UNMANAGED):
                    break
                time.sleep(1)
            else:
                print('Adapter did not become available.')
                return False

            # Stopping NetworkManager invalidates the connection object we
            # created before the reload. Look the profile up again.
            print('Looking up connection again after NetworkManager restart...')
            conn = _find_connection(conn_uuid)
            if conn is None:
                print(f'Connection {conn_name} not found after restart.')
                return False

        NetworkManager.NetworkManager.ActivateConnection(conn, dev, "/")
        print(f"Activated connection={conn_name}.")

        if conn_type == CONN_TYPE_HOTSPOT:
            print('Waiting for hotspot to become active...')
            poll_for = 20
        else:
            print('Waiting up to 25 seconds for the connection to come up...')
            poll_for = 25

        loop_count = 0
        while loop_count < poll_for:
            candidate = find_wifi_device(target_mac)
            if candidate is not None:
                dev = candidate
            state = dev.State
            if state == NetworkManager.NM_DEVICE_STATE_ACTIVATED:
                break
            if state in (NetworkManager.NM_DEVICE_STATE_DISCONNECTED,
                         NetworkManager.NM_DEVICE_STATE_FAILED):
                print(f'  activation ended, device state={state}')
                break
            if loop_count % 5 == 0:
                print(f'  still connecting, device state={state}')
            time.sleep(1)
            loop_count += 1

        if dev.State == NetworkManager.NM_DEVICE_STATE_ACTIVATED:
            print(f'Connection {conn_name} is live.')
            if conn_type != CONN_TYPE_HOTSPOT:
                try:
                    settings = conn.GetSettings()
                    settings['connection']['autoconnect'] = True
                    conn.Update(settings)
                    print(f'Enabled autoconnect on {conn_name}.')
                except Exception as e:
                    print(f'Could not enable autoconnect: {e}')
            return True

        # Remove the failed client profile so a retry cannot pick it up
        # (it may hold a wrong password).
        if conn_type != CONN_TYPE_HOTSPOT:
            try:
                conn.Delete()
            except Exception as e:
                print(f'Could not delete failed profile: {e}')

        print(f'Connection {conn_name} failed.')
        return False

    except Exception as e:
        print(f'Connection error {e}')

    print(f'Connection {conn_name} failed.')
    return False




