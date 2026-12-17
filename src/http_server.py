# Our main wifi-connect application, which is based around an HTTP server.

import os, getopt, sys, json, atexit, socket, time, threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlparse
from io import BytesIO

# Local modules
import netman
import dnsmasq

# Defaults
ADDRESS = '192.168.42.1'
PORT = 80
UI_PATH = '../ui'

# Set by the "Switch now" button so the 20s hold can end early.
skip_wait = threading.Event()
# Print the submitted password and extra connect details when True.
debug_mode = False

# How long the hotspot stays up after a client connection made on a separate
# adapter succeeds, so the user can read the result (or press "Close hotspot").
SUCCESS_HOLD_SECONDS = 30

# Progress of a connection made on a client adapter other than the hotspot
# adapter, polled by the UI via /status.
#   state: idle | connecting | connected | failed
connect_status = {'state': 'idle', 'ip': '', 'ssid': ''}


#------------------------------------------------------------------------------
# called at exit
def cleanup():
    print("Cleaning up prior to exit.")
    dnsmasq.stop()
    netman.stop_hotspot()


#------------------------------------------------------------------------------
# Threaded so the skip button can be handled while /connect is waiting.
class MyHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    def __init__(self, base_path, server_address, RequestHandlerClass):
        self.base_path = base_path
        HTTPServer.__init__(self, server_address, RequestHandlerClass)


#------------------------------------------------------------------------------
# A custom http request handler class factory.
# Handle the GET and POST requests from the UI form and JS.
# The class factory allows us to pass custom arguments to the handler.
# scan_cache is a dict {adapter MAC: list of SSID dicts}; it is shared by all
# handler instances.
def RequestHandlerClassFactory(address, scan_cache, rcode):

    class MyHTTPReqHandler(SimpleHTTPRequestHandler):

        def __init__(self, *args, **kwargs):
            # We must set our custom class properties first, since __init__() of
            # our super class will call do_GET().
            self.address = address
            self.scan_cache = scan_cache
            self.rcode = rcode
            super(MyHTTPReqHandler, self).__init__(*args, **kwargs)

        # See if this is a specific request, otherwise let the server handle it.
        def do_GET(self):

            print(f'do_GET {self.path}')

            # Handle the hotspot starting and a computer connecting to it,
            # we have to return a redirect to the gateway to get the 
            # captured portal to show up.
            if '/hotspot-detect.html' == self.path:
                self.send_response(301) # redirect
                new_path = f'http://{self.address}/'
                print(f'redirecting to {new_path}')
                self.send_header('Location', new_path)
                self.end_headers()

            if '/generate_204' == self.path:
                self.send_response(301) # redirect
                new_path = f'http://{self.address}/'
                print(f'redirecting to {new_path}')
                self.send_header('Location', new_path)
                self.end_headers()

            # Skip the 20 second hold and switch networks now.
            if '/skip' == self.path:
                skip_wait.set()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'OK\n')
                print('Skip requested; ending hotspot hold early.')
                return

            # Handle a REST API request to return the device hostname
            if '/hostname' == self.path:
                self.send_response(200)
                self.end_headers()
                response = BytesIO()
                response.write(socket.gethostname().encode('utf-8'))
                print(f'GET {self.path} returning: {response.getvalue()}')
                self.wfile.write(response.getvalue())
                return

            # Handle a REST API request to return the device registration code
            if '/regcode' == self.path:
                self.send_response(200)
                self.end_headers()
                response = BytesIO()
                response.write(self.rcode.encode('utf-8'))
                print(f'GET {self.path} returning: {response.getvalue()}')
                self.wfile.write(response.getvalue())
                return

            # Handle a REST API request to return the list of Wi-Fi adapters.
            if '/interfaces' == self.path:
                self.send_response(200)
                self.end_headers()
                devices = netman.describe_wifi_devices()
                # Default selection: first adapter that is not the hotspot one.
                default = ''
                for d in devices:
                    if not d['is_ap']:
                        default = d['mac']
                        break
                if not default and devices:
                    default = devices[0]['mac']
                body = json.dumps({'devices': devices, 'default': default})
                print(f'GET {self.path} returning: {body}')
                self.wfile.write(body.encode('utf-8'))
                return

            # Progress of a connection on a separate client adapter.
            if '/status' == urlparse(self.path).path:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(connect_status).encode('utf-8'))
                return

            # Handle a REST API request to return the list of SSIDs.
            # Optional ?iface=<adapter MAC> selects the adapter to list.
            if '/networks' == urlparse(self.path).path:
                self.send_response(200)
                self.end_headers()
                response = BytesIO()
                query = parse_qs(urlparse(self.path).query)
                req_mac = query.get('iface', [''])[0].upper()
                ap_mac = netman.AP_MAC or ''
                if not req_mac:
                    req_mac = ap_mac
                if req_mac == ap_mac:
                    # The hotspot adapter cannot scan while it runs the
                    # hotspot; use the list taken before it started.
                    ssids = self.scan_cache.get(req_mac, [])
                else:
                    ssids = netman.get_list_of_access_points(
                            req_mac, rescan_if_empty=True)
                    self.scan_cache[req_mac] = ssids
                """ map whatever we get from net man to our constants:
                Security:
                    NONE         
                    HIDDEN         
                    WEP         
                    WPA        
                    WPA2      
                    ENTERPRISE
                Required user input (from UI form):
                    NONE                   - No input requried.
                    HIDDEN, WEP, WPA, WPA2 - Need password.
                    ENTERPRISE             - Need username and password.
                """
                response.write(json.dumps(ssids).encode('utf-8'))
                print(f'GET {self.path} returning: {response.getvalue()}')
                self.wfile.write(response.getvalue())
                return

            # Not sure if this is just OSX hitting the captured portal,
            # but we need to exit if we get it.
            if '/bag' == self.path:
                sys.exit()

            # All other requests are handled by the server which vends files 
            # from the ui_path we were initialized with.
            super().do_GET()


        # test with: curl localhost:5000 -d "{'name':'value'}"
        def do_POST(self):
            content_length = int(self.headers['Content-Length'])
            body = self.rfile.read(content_length)
            self.send_response(200)
            self.end_headers()
            response = BytesIO()
            fields = parse_qs(body.decode('utf-8'))
            #print(f'POST received: {fields}')

            # Parse the form post
            FORM_SSID = 'ssid'
            FORM_HIDDEN_SSID = 'hidden-ssid'
            FORM_USERNAME = 'identity'
            FORM_PASSWORD = 'passphrase'

            if FORM_SSID not in fields:
                print(f'Error: POST is missing {FORM_SSID} field.')
                return

            ssid = fields[FORM_SSID][0]
            password = None
            username = None
            if FORM_HIDDEN_SSID in fields: 
                ssid = fields[FORM_HIDDEN_SSID][0] # override with hidden name
            if FORM_USERNAME in fields: 
                username = fields[FORM_USERNAME][0] 
            if FORM_PASSWORD in fields: 
                password = fields[FORM_PASSWORD][0] 

            if debug_mode:
                print(f'DEBUG connect request ssid={ssid!r} password={password!r} username={username!r}') 

            # Look up the ssid in the list we sent, to find out its security
            # type for the new connection we have to make
            conn_type = netman.CONN_TYPE_SEC_NONE # Open, no auth AP

            if FORM_HIDDEN_SSID in fields: 
                conn_type = netman.CONN_TYPE_SEC_PASSWORD # Assumption...

            # Which adapter should make the connection? (MAC from the UI;
            # default is the hotspot adapter.)
            ap_mac = netman.AP_MAC or ''
            client_mac = fields.get('iface', [''])[0].upper() or ap_mac
            separate_adapter = client_mac != ap_mac

            for s in self.scan_cache.get(client_mac, []):
                if FORM_SSID in s and ssid == s[FORM_SSID]:
                    if s['security'] == "ENTERPRISE":
                        conn_type = netman.CONN_TYPE_SEC_ENTERPRISE
                    elif s['security'] == "NONE":
                        conn_type = netman.CONN_TYPE_SEC_NONE 
                    else:
                        # all others need a password
                        conn_type = netman.CONN_TYPE_SEC_PASSWORD
                    break

            response.write(b'OK\n')
            self.wfile.write(response.getvalue())
            skip_wait.clear()

            if separate_adapter:
                # The client adapter is not the one running the hotspot, so
                # the hotspot (and this page) stay up while we connect and
                # the UI polls /status for the result.
                connect_status.update(state='connecting', ip='', ssid=ssid)
                print(f'Connecting to {ssid!r} on adapter {client_mac} '
                      f'(hotspot stays up)...')
                success = netman.connect_to_AP(conn_type=conn_type, ssid=ssid, \
                        username=username, password=password, \
                        client_mac=client_mac)
                if not success:
                    print('Connection failed; hotspot is still up for a retry.')
                    connect_status.update(state='failed')
                    return

                connect_status.update(state='connected',
                                      ip=netman.get_device_ip(client_mac))
                print(f'Connected! Holding hotspot up to '
                      f'{SUCCESS_HOLD_SECONDS} seconds (or until Close hotspot)...')
                skip_wait.wait(SUCCESS_HOLD_SECONDS)
                dnsmasq.stop()
                netman.stop_hotspot()
                print('Exiting app.')
                os._exit(0)

            # Same adapter as the hotspot: the page shows a countdown.
            # Keep the hotspot up for up to 20 seconds (or until /skip).
            print('Holding hotspot for up to 20 seconds (or until Switch now)...')
            for _ in range(20):
                if skip_wait.wait(1):
                    print('Switch now pressed.')
                    break

            # Stop the hotspot
            netman.stop_hotspot()

            # Connect to the user's selected AP
            success = netman.connect_to_AP(conn_type=conn_type, ssid=ssid, \
                    username=username, password=password, \
                    client_mac=client_mac)

            # Handle success or failure of the new connection
            if success:
                print('Connected!  Exiting app.')
                # sys.exit() only ends this request thread. Exit the process.
                os._exit(0)
            else:
                print(f'Connection failed, restarting the hotspot.')

                # Update the list of SSIDs since we are not connected
                self.scan_cache[ap_mac] = \
                        netman.get_list_of_access_points(ap_mac)

                # Start the hotspot again
                netman.start_hotspot() 

    return  MyHTTPReqHandler # the class our factory just created.


#------------------------------------------------------------------------------
# Create the hotspot, start dnsmasq, start the HTTP server.
def main(address, port, ui_path, rcode, delete_connections, ap_adapter=None):

    # See if caller wants to delete all existing connections first
    if delete_connections:
        netman.delete_all_wifi_connections()

    # Check if we are already connected, if so we are done.
    if netman.have_active_internet_connection():
        print('Already connected to the internet, nothing to do, exiting.')
        sys.exit()

    # Get list of available AP from net man.  
    # Must do this AFTER deleting any existing connections (above),
    # and BEFORE starting our hotspot (or the hotspot will be the only thing
    # in the list).
    # Decide which adapter hosts the hotspot (the others can be used as the
    # client adapter from the UI).
    if netman.select_ap_device(ap_adapter) is None:
        sys.exit(1)
    ap_mac = netman.AP_MAC

    # This list is for the hotspot adapter only; it cannot scan once it runs
    # the hotspot. Other adapters are scanned live when the UI asks.
    scan_cache = {ap_mac: netman.get_list_of_access_points(ap_mac)}

    # Start the hotspot
    if not netman.start_hotspot():
        print('Error starting hotspot, exiting.')
        sys.exit(1)

    # Start dnsmasq (to advertise us as a router so captured portal pops up
    # on the users machine to vend our UI in our http server)
    dnsmasq.start(netman.get_ap_interface())

    # Find the ui directory which is up one from where this file is located.
    web_dir = os.path.join(os.path.dirname(__file__), ui_path)
    print(f'HTTP serving directory: {web_dir} on {address}:{port}')

    # Change to this directory so the HTTPServer returns the index.html in it 
    # by default when it gets a GET.
    os.chdir(web_dir)

    # Host:Port our HTTP server listens on
    server_address = (address, port)

    # Custom request handler class (so we can pass in our own args)
    MyRequestHandlerClass = RequestHandlerClassFactory(address, scan_cache, rcode)

    # Start an HTTP server to serve the content in the ui dir and handle the 
    # POST request in the handler class.
    print(f'Waiting for a connection to our hotspot {netman.get_hotspot_SSID()} ...')
    httpd = MyHTTPServer(web_dir, server_address, MyRequestHandlerClass)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        dnsmasq.stop()
        netman.stop_hotspot()
        httpd.server_close()


#------------------------------------------------------------------------------
# Util to convert a string to an int, or provide a default.
def string_to_int(s, default):
    try:
        return int(s)
    except ValueError:
        return default


#------------------------------------------------------------------------------
# Entry point and command line argument processing.
if __name__ == "__main__":
    atexit.register(cleanup)

    address = ADDRESS
    port = PORT
    ui_path = UI_PATH
    delete_connections = False
    rcode = ''
    ap_adapter = None

    usage = ''\
f'Command line args: \n'\
f'  -a <HTTP server address>     Default: {address} \n'\
f'  -p <HTTP server port>        Default: {port} \n'\
f'  -u <UI directory to serve>   Default: "{ui_path}" \n'\
f'  -d Delete Connections First  Default: {delete_connections} \n'\
f'  -r Device Registration Code  Default: "" \n'\
f'  -i <hotspot adapter>         Interface name or MAC of the adapter that hosts \n'\
f'                               the hotspot. Default: the onboard (brcmfmac) adapter \n'\
f'  --debug                      Print submitted Wi-Fi password and extra connect logs \n'\
f'  -h Show help.\n'

    try:
        opts, args = getopt.getopt(sys.argv[1:], "a:p:u:r:i:dh", ["debug"])
    except getopt.GetoptError:
        print(usage)
        sys.exit(2)

    for opt, arg in opts:
        if opt == '-h':
            print(usage)
            sys.exit()

        elif opt in ("-d"):
           delete_connections = True

        elif opt in ("--debug"):
           debug_mode = True

        elif opt in ("-r"):
            rcode = arg

        elif opt in ("-i"):
            ap_adapter = arg

        elif opt in ("-a"):
            address = arg

        elif opt in ("-p"):
            port = string_to_int(arg, port)

        elif opt in ("-u"):
            ui_path = arg

    print(f'Address={address}')
    print(f'Port={port}')
    print(f'UI path={ui_path}')
    print(f'Device registration code={rcode}')
    print(f'Delete Connections={delete_connections}')
    print(f'Debug={debug_mode}')
    print(f'Hotspot adapter={ap_adapter or "(auto)"}')
    main(address, port, ui_path, rcode, delete_connections, ap_adapter)


