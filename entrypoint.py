import os
import json
import time
import re
import requests
import ast
import threading
from subprocess import check_output
from datetime import datetime, timedelta
import logging
import sys

# ---------- Logging Setup ----------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("vpn-monitor")

# ---------- Transmission Monitoring ----------
class ServerInfo:
    def __init__(self, name, addresses):
        self.name = name
        self.addresses = addresses

    def __repr__(self):
        return f"ServerInfo(name={self.name}, addresses={self.addresses})"

# Transmission constants/env
BASE_URL = "http://localhost:9091"
OPEN_VPN_CONFIG_PATH = os.getenv('OPEN_VPN_CONFIG_PATH', '/vpn/client.ovpn')
ZERO_TIME_IN_MINUTES = int(os.getenv('ZERO_TIME_IN_MINUTES', 5))
AUTH_JSON_PATH = os.getenv('AUTH_JSON_PATH', '/auth.json')
SERVERS_JSON_PATH = os.getenv('SERVERS_JSON_PATH', '/vpn/servers.json')
TRANSMISSION_INTERVAL = int(os.getenv('INTERVAL', 60))
TRANSMISSION_STATUS_ENDPOINT = os.getenv('TRANSMISSION_STATUS_ENDPOINT')
TRANSMISSION_STATUS_ENABLED = ast.literal_eval(os.getenv('TRANSMISSION_STATUS_ENABLED', 'False'))
if TRANSMISSION_STATUS_ENABLED is None:
    TRANSMISSION_STATUS_ENABLED = False
if (TRANSMISSION_STATUS_ENDPOINT is None or TRANSMISSION_STATUS_ENDPOINT == "") and TRANSMISSION_STATUS_ENABLED:
    logger.error("[transmission-monitor] TRANSMISSION_STATUS_ENDPOINT environment variable is empty.")
    exit(1)

Zero_Time_Start = None
Current_Data = {}

def extract_current_server() -> ServerInfo | None:
    with open(OPEN_VPN_CONFIG_PATH, "r") as f:
        lines = f.readlines()

    for i, line in enumerate(lines):
        line = line.strip()
        if line.startswith("#"):
            match = re.match(r"#\s*(.+)", line)
            if match:
                server_name = match.group(1).strip()
                addresses = []
                for j in range(i + 1, len(lines)):
                    next_line = lines[j].strip()
                    if next_line.startswith("remote"):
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
                next_index = (servers.index(server) + 1) % len(servers)
                return servers[next_index]
    return current_server

def set_server_in_config(server: ServerInfo):
    with open(OPEN_VPN_CONFIG_PATH, "r") as f:
        lines = f.readlines()

    new_lines = []
    remote_start_block = -1
    for line in lines:
        if line.startswith("#") or not line.strip().startswith("remote"):
            new_lines.append(line)
        if remote_start_block <= 0 and line.startswith("remote"):
            # replace server name comment
            for i in range(5):
                current = len(new_lines) - i - 1
                if new_lines[current].startswith("#") and "free" in new_lines[current].lower():
                    new_lines.remove(new_lines[current])
                    break
            new_lines.append(f"# {server.name}\n")
            remote_start_block = len(new_lines) - 1

    # Add new addresses
    for i, address in enumerate(server.addresses):
        new_lines.insert(remote_start_block + i + 1, f"{address}\n")

    with open(OPEN_VPN_CONFIG_PATH, "w") as f:
        f.writelines(new_lines)

    logger.info(f"[transmission-monitor] Updated OpenVPN config with server: {server.name} "
                f"with addresses: {', '.join(server.addresses)}")

def get_available_servers() -> list[ServerInfo]:
    with open(SERVERS_JSON_PATH, 'r') as file:
        server_data = json.load(file)
        return [ServerInfo(server["name"], server["addresses"]) for server in server_data]

def switch_vpn_servers():
    global Current_Data
    current_server = extract_current_server()
    servers = get_available_servers()
    if not servers:
        logger.warning("[transmission-monitor] No available servers found.")
        return
    if not current_server:
        current_server = servers[0]
        set_server_in_config(current_server)
        logger.info(f"[transmission-monitor] Defaulted to first server: {current_server.name}")
        return
    set_server_in_config(get_next_server(current_server, servers))
    Current_Data['currentServer'] = current_server.name
    logger.info(f"[transmission-monitor] Switched server from: {current_server.name}")

def process_results(data):
    global Zero_Time_Start
    global Current_Data
    arguments = data.get('arguments', {})
    downloadSpeed = arguments.get('downloadSpeed', 0)
    activeTorrents = arguments.get('activeTorrentCount', 0)
    Current_Data['activeTorrents'] = activeTorrents
    Current_Data['downloadSpeed'] = downloadSpeed
    if activeTorrents > 0:
        if downloadSpeed == 0 and Zero_Time_Start is not None and datetime.now() - Zero_Time_Start > timedelta(minutes=ZERO_TIME_IN_MINUTES):
            logger.warning("[transmission-monitor] Download speed has been zero too long. Switching servers.")
            switch_vpn_servers()
            Zero_Time_Start = None
        elif downloadSpeed == 0:
            if Zero_Time_Start is None:
                Zero_Time_Start = datetime.now()
            logger.info("[transmission-monitor] Download speed is 0")
        else:
            Zero_Time_Start = None
        if TRANSMISSION_STATUS_ENABLED:
            send_data_to_endpoint(Current_Data)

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


def get_transmission_stats():
    baseUrl = os.getenv('TRANSMISSION_URL', BASE_URL)
    url = f"{baseUrl}/transmission/rpc"

    with open(AUTH_JSON_PATH, 'r') as file:
        authData = json.load(file)
    auth = (authData['username'], authData['password'])

    headers = {"Content-Type": "application/json"}
    session_id = None

    try:
        response = requests.post(url, auth=auth, headers=headers)
        if response.status_code == 409 and 'X-Transmission-Session-Id' in response.headers:
            session_id = response.headers['X-Transmission-Session-Id']
            logger.info("[transmission-monitor] Got new session ID.")
        else:
            response.raise_for_status()
    except Exception as e:
        logger.error(f"[transmission-monitor] Error connecting to Transmission: {e}")
        return

    headers['X-Transmission-Session-Id'] = session_id or ""
    payload = {"method": "session-stats", "arguments": {}}

    try:
        response = requests.post(url, auth=auth, headers=headers, data=json.dumps(payload))
        response.raise_for_status()
        data = response.json()
        if data.get('result') == 'success':
            process_results(data)
        else:
            logger.warning("[transmission-monitor] No session stats found.")
    except Exception as e:
        logger.error(f"[transmission-monitor] Error fetching stats: {e}")

def monitor_transmission():
    while True:
        get_transmission_stats()
        time.sleep(TRANSMISSION_INTERVAL)

# ---------- Container Monitoring ----------
CONTAINER = os.getenv('CONTAINER', 'openvpn-client')
WEBHOOK_URL = os.getenv('WEBHOOK_URL', 'http://localhost:8080/webhook')
HEALTH_INTERVAL = int(os.getenv('HEALTH_INTERVAL', 60))
FILE_PATH = os.getenv("STATUS_DATA_PATH",'/data/status.json')

def monitor_container():
    logger.info(f"Monitoring container: {CONTAINER}")
    logger.info(f"Webhook URL: {WEBHOOK_URL}")
    logger.info(f"Interval: {HEALTH_INTERVAL}s")

    while True:
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        try:
            health = check_output(['docker', 'inspect', '--format={{.State.Health.Status}}', CONTAINER]).decode().strip()
        except Exception:
            health = "unknown"

        jsonData = {"container": CONTAINER, "status": health, "executionDate": timestamp}

        lastStatus, lastExecEpoch = "unknown", 0
        if os.path.exists(FILE_PATH):
            try:
                with open(FILE_PATH, 'r') as file:
                    data = json.load(file)
                    lastStatus = data['status']
                    lastExecution = data['executionDate']
                    lastExecEpoch = datetime.strptime(lastExecution, '%Y-%m-%d %H:%M:%S').timestamp()
            except Exception:
                pass

        currentEpoch = datetime.now().timestamp()
        tenIntervals = HEALTH_INTERVAL * 10

        with open(FILE_PATH, 'w') as file:
            json.dump(jsonData, file)

        if lastStatus != health or (currentEpoch - lastExecEpoch) >= tenIntervals:
            logger.info(f"[{timestamp}] [{CONTAINER}] Status changed from '{lastStatus}' to '{health}'")
            try:
                response = requests.post(WEBHOOK_URL, headers={'Content-Type': 'application/json'}, data=json.dumps(jsonData))
                if response.status_code == 200:
                    logger.info(f"[{timestamp}] Webhook sent successfully")
                else:
                    logger.warning(f"[{timestamp}] Webhook failed with {response.status_code}")
            except Exception as e:
                logger.error(f"[{timestamp}] Webhook error: {e}")

        time.sleep(HEALTH_INTERVAL)

# ---------- Entry Point ----------
if __name__ == "__main__":
    t1 = threading.Thread(target=monitor_transmission, daemon=True)
    t2 = threading.Thread(target=monitor_container, daemon=True)
    logger.info("Starting eternal Processes")
    t1.start()
    t2.start()

    # keep main thread alive
    while True:
        time.sleep(60)
