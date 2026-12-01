# Start a local hotspot using NetworkManager.

# You must use https://developer.gnome.org/NetworkManager/1.2/spec.html
# to see the DBUS API that the python-NetworkManager module is communicating
# over (the module documentation is scant).

import NetworkManager
import uuid, os, sys, time, socket, subprocess

# This is needed to work with NetworkManager 1.30.6 and python-networkmanager 2.2      
from dbus.mainloop.glib import DBusGMainLoop
DBusGMainLoop(set_as_default = True)

HOTSPOT_CONNECTION_NAME = 'hotspot'
GENERIC_CONNECTION_NAME = 'python-wifi-connect'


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
def get_list_of_access_points():
    # bit flags we use when decoding what we get back from NetMan for each AP
    NM_SECURITY_NONE       = 0x0
    NM_SECURITY_WEP        = 0x1
    NM_SECURITY_WPA        = 0x2
    NM_SECURITY_WPA2       = 0x4
    NM_SECURITY_ENTERPRISE = 0x8
   
    

    ssids = [] # list we return

    for dev in NetworkManager.NetworkManager.GetDevices():
        if dev.DeviceType != NetworkManager.NM_DEVICE_TYPE_WIFI:
            continue
        for ap in dev.GetAccessPoints():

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
def connect_to_AP(conn_type=None, conn_name=GENERIC_CONNECTION_NAME, \
        ssid=None, username=None, password=None):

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
                           'interface-name': 'wlan0',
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

        NetworkManager.Settings.AddConnection(conn_dict)
        print(f"Added connection {conn_name} of type {conn_str}")

        # Now find this connection and its device
        connections = NetworkManager.Settings.ListConnections()
        connections = dict([(x.GetSettings()['connection']['id'], x) for x in connections])
        conn = connections[conn_name]

        # Find a suitable device
        ctype = conn.GetSettings()['connection']['type']
        dtype = {'802-11-wireless': NetworkManager.NM_DEVICE_TYPE_WIFI}.get(ctype,ctype)
        devices = NetworkManager.NetworkManager.GetDevices()

        for dev in devices:
            if dev.DeviceType == dtype:
                break
        else:
            print(f"connect_to_AP() Error: No suitable and available {ctype} device found.")
            return False

        # For a normal network the hotspot is already deleted. Stop the
        # holders, reload the Broadcom driver, then activate the client
        # profile. Always bring NetworkManager and the radio back.
        if conn_type != CONN_TYPE_HOTSPOT:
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

            print('Waiting for wlan0 to become available...')
            for _ in range(30):
                devices = NetworkManager.NetworkManager.GetDevices()
                dev = None
                for candidate in devices:
                    if candidate.DeviceType == dtype:
                        dev = candidate
                        break
                if dev is None:
                    print('  wlan0 not listed yet')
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
                print('wlan0 did not become available.')
                return False

            # Stopping NetworkManager invalidates the connection object we
            # created before the reload. Look the profile up again.
            print('Looking up connection again after NetworkManager restart...')
            connections = NetworkManager.Settings.ListConnections()
            connections = dict([(x.GetSettings()['connection']['id'], x)
                                for x in connections])
            if conn_name not in connections:
                print(f'Connection {conn_name} not found after restart.')
                return False
            conn = connections[conn_name]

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
            devices = NetworkManager.NetworkManager.GetDevices()
            for candidate in devices:
                if candidate.DeviceType == dtype:
                    dev = candidate
                    break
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

        print(f'Connection {conn_name} failed.')
        return False

    except Exception as e:
        print(f'Connection error {e}')

    print(f'Connection {conn_name} failed.')
    return False




