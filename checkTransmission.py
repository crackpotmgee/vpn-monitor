import requests
import json
import os
import time
import re
import ast
from datetime import datetime, timedelta

class ServerInfo:
    def __init__(self, name, addresses):
        self.name = name
        self.addresses = addresses

    def __repr__(self):
        return f"ServerInfo(name={self.name}, addresses={self.addresses})"

# Constants
BASE_URL = "http://localhost:9091"
OPEN_VPN_CONFIG_PATH = os.getenv('OPEN_VPN_CONFIG_PATH', '/vpn/client.ovpn')
ZERO_TIME_IN_MINUTES = int(os.getenv('ZERO_TIME_IN_MINUTES', 5))  # Default to 5 minutes if not set
AUTH_JSON_PATH = os.getenv('AUTH_JSON_PATH', '/auth.json')
SERVERS_JSON_PATH = os.getenv('SERVERS_JSON_PATH', '/vpn/servers.json')
Zero_Time_Start = None

# Environment Variables
INTERVAL = int(os.getenv('INTERVAL', 60))  # Default interval of 60 seconds if not set
TRANSMISSION_STATUS_ENDPOINT = os.getenv('TRANSMISSION_STATUS_ENDPOINT')
TRANSMISSION_STATUS_ENABLED = ast.literal_eval(os.getenv('TRANSMISSION_STATUS_ENABLED','False'))
if TRANSMISSION_STATUS_ENABLED == None:
    TRANSMISSION_STATUS_ENABLED = False
if (TRANSMISSION_STATUS_ENDPOINT is None or TRANSMISSION_STATUS_ENDPOINT == "") and TRANSMISSION_STATUS_ENABLED :
	print("[vpn-monitor] [transmission-monitor] {TRANSMISSION_STATUS_ENDPOINT} Environemnt variable is empty.")
	exit(1)

def send_data_to_endpoint(data):
    headers = {
        "Content-Type": "application/json"
    }
    try:
        response = requests.post(TRANSMISSION_STATUS_ENDPOINT, headers=headers, data=json.dumps(data))
        response.raise_for_status()
        print("[vpn-monitor] [transmission-monitor] Data sent successfully to {TRANSMISSION_STATUS_ENDPOINT}")
    except requests.exceptions.RequestException as e:
        print(f"[vpn-monitor] [transmission-monitor] Error sending data to {TRANSMISSION_STATUS_ENDPOINT}: {e}")

def extract_current_server() -> ServerInfo | None:
    with open(OPEN_VPN_CONFIG_PATH, "r") as f:
        lines = f.readlines()

    for i, line in enumerate(lines):
        line = line.strip()
        if line.startswith("#"):
            # Extract server name from comment, e.g. "# my-server-name"
            match = re.match(r"#\s*(.+)", line)
            if match:
                server_name = match.group(1).strip()

                # Collect following remote addresses
                addresses = []
                for j in range(i + 1, len(lines)):
                    next_line = lines[j].strip()
                    if next_line.startswith("remote"):
                        # remove the "remote " prefix
                        addresses.append(next_line[len("remote "):].strip())
                    elif next_line.startswith("#") or not next_line:
                        continue
                    else:
                        break

                if addresses:
                    return ServerInfo(server_name, addresses)

    return None

	
def get_next_server(current_server, servers) -> ServerInfo:
    if current_server:
        for server in servers:
            if current_server.name == server.name:
                # Return the next server in the list
                next_index = (servers.index(server) + 1) % len(servers)
                return  servers[next_index]
            
    return current_server

def set_server_in_config(server: ServerInfo):
    with open(OPEN_VPN_CONFIG_PATH, "r") as f:
        lines = f.readlines()

    new_lines = []
    remote_start_block = -1
    remote_end_block = -1
    for line in lines:
        # Keep comments and non-remote lines
        if line.startswith("#") or not line.strip().startswith("remote"):
            new_lines.append(line)
        if remote_start_block <= 0 and line.startswith("remote"):
            # replace server name
            for i in range(5):
                current = len(new_lines) - i - 1
                if new_lines[current].startswith("#") and "free" in new_lines[current].lower():
                    new_lines.remove(new_lines[current])
                    break
            new_lines.append(f"# {server.name}\n")
            # We found the first remote line, start replacing from here
            remote_start_block = len(new_lines) - 1
        elif remote_start_block > 0 and line.startswith("remote"):
            remote_end_block = len(new_lines) - 1 

    # Add the new server addresses
    address_count = 1
    for address in server.addresses:
        new_lines.insert(remote_start_block + address_count, f"remote {address}\n")
        address_count += 1

    # Write everything back
    with open(OPEN_VPN_CONFIG_PATH, "w") as f:
        f.writelines(new_lines)

    print(
        f"[vpn-monitor] [transmission-monitor] Updated OpenVPN config with server: {server.name} "
        f"with addresses: {', '.join(server.addresses)}"
    )
def get_available_servers() -> list[ServerInfo]:
    with open(SERVERS_JSON_PATH, 'r') as file:
        server_data = json.load(file)
        return [ServerInfo(server["name"], server["addresses"]) for server in server_data]

def switch_vpn_servers():
    current_server = extract_current_server()
    servers = get_available_servers()
    if not servers:
        print("[vpn-monitor] [transmission-monitor] No available servers found in the configuration.")
        return
    if not current_server:
        print("[vpn-monitor] [transmission-monitor] No current server found in OpenVPN config.")
        current_server = servers[0]  # Default to the first server if none is found
        set_server_in_config(current_server)
        print(f"[vpn-monitor] [transmission-monitor] Current server: {current_server.name}")
        return
    
    set_server_in_config(get_next_server(current_server, servers))
    
    print(f"[vpn-monitor] [transmission-monitor] Switched to next server: {current_server.name}")
    return

def process_results(data):
    global Zero_Time_Start
    if 'arguments' in data:
        arguments = data['arguments']
        activeTorrents = arguments['activeTorrentCount'] or 0
        pausedTorrents = arguments['pausedTorrentCount'] or 0
        torrentCount = arguments['torrentCount'] or 0
        downloadSpeed = arguments['downloadSpeed'] or 0
        uploadSpeed = arguments['uploadSpeed'] or 0
    if activeTorrents > 0:
        if downloadSpeed == 0 and Zero_Time_Start is not None and datetime.now() - Zero_Time_Start > timedelta(minutes=ZERO_TIME_IN_MINUTES):
            print("[vpn-monitor] [transmission-monitor] Download speed has been zero for too long. Switching VPN servers.")
            switch_vpn_servers()
            Zero_Time_Start = None  # Reset the zero time start after switching servers
        elif downloadSpeed == 0:
            if Zero_Time_Start is None:
                # Start the zero time counter if it hasn't been started yet
                Zero_Time_Start = datetime.now()  # Start the zero time counter
            print("[vpn-monitor] [transmission-monitor] Download speed is 0")
        elif downloadSpeed > 0:
            Zero_Time_Start = None  # Reset the zero time start if download speed is greater than 0
    
def get_transmission_stats():
    baseUrl = os.getenv('TRANSMISSION_URL', BASE_URL)
    url = f"{baseUrl}/transmission/rpc"
    
    with open(AUTH_JSON_PATH, 'r') as file:
        authData = json.load(file)
    auth = (authData['username'], authData['password'])
    
    session_id = None
    headers = {"Content-Type": "application/json"}
    
    # First request to get the session ID if it's expired
    try:
        response = requests.post(url, auth=auth, headers=headers)
        if response.status_code == 409 and 'X-Transmission-Session-Id' in response.headers:
            session_id = response.headers['X-Transmission-Session-Id']
            print("[vpn-monitor] [transmission-monitor] Session ID obtained. Retrying the request.")
        else:
            response.raise_for_status()  # Catches other HTTP errors
    except requests.exceptions.RequestException as e:
        print(f"[vpn-monitor] [transmission-monitor] Error during initial connection to Transmission: {e}")
        return
    
    headers['X-Transmission-Session-Id'] = session_id if session_id else ""
    
    # Second request to get the actual stats
    payload = {
        "method": "session-stats",
        "arguments": {}
    }
    
    try:
        response = requests.post(url, auth=auth, headers=headers, data=json.dumps(payload))
        response.raise_for_status()
        data = response.json()
        
        if 'result' in data and data['result'] == 'success':
            process_results(data)
        else:
            print("[vpn-monitor] [transmission-monitor] No session stats found in the response.")
    
    except requests.exceptions.RequestException as e:
        print(f"[vpn-monitor] [transmission-monitor] Error connecting to Transmission RPC: {e}")
    except json.JSONDecodeError:
        print("[vpn-monitor] [transmission-monitor] Error decoding JSON response.")


if __name__ == "__main__":
    while True:
        get_transmission_stats()
        time.sleep(INTERVAL)


