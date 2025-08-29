import os
from subprocess import check_output
import json
from datetime import datetime, timedelta
import requests
import time

# Default values for environment variables
CONTAINER = os.getenv('CONTAINER', 'openvpn-client')
WEBHOOK_URL = os.getenv('WEBHOOK_URL', 'http://localhost:8080/webhook')
INTERVAL = int(os.getenv('INTERVAL', 60))  # default to 60s if not set
FILE_PATH = '/data/status.json'

print(f"[vpn-monitor] Monitoring container: {CONTAINER}")
print(f"[vpn-monitor] Webhook URL: {WEBHOOK_URL}")
print(f"[vpn-monitor] Interval: {INTERVAL}s")

while True:
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        health = check_output(['docker', 'inspect', '--format=\'{{.State.Health.Status}}\'', CONTAINER]).decode('utf-8').strip()
    except Exception as e:
        health = "unknown"
    
    print(f"[{timestamp}] [{CONTAINER}] Health status: {health}")
    jsonData = {
        "container": CONTAINER,
        "status": health,
        "executionDate": timestamp
    }

    if os.path.exists(FILE_PATH):
        try:
            with open(FILE_PATH, 'r') as file:
                data = json.load(file)
                lastStatus = data['status']
                lastExecution = data['executionDate']
                lastExecEpoch = datetime.strptime(lastExecution, '%Y-%m-%d %H:%M:%S').timestamp()
        except Exception as e:
            lastStatus = "unknown"
            lastExecEpoch = 0
    else:
        lastStatus = "unknown"
        lastExecEpoch = 0

    currentEpoch = datetime.now().timestamp()
    tenIntervals = INTERVAL * 10

    with open(FILE_PATH, 'w') as file:
        json.dump(jsonData, file)

    if lastStatus != health or (currentEpoch - lastExecEpoch) >= tenIntervals:
        print(f"[{timestamp}] [{CONTAINER}] Health status changed from '{lastStatus}' to '{health}'")
        # Send webhook
        print(f"[{timestamp}] [{CONTAINER}] Sending webhook...")
        response = requests.post(WEBHOOK_URL, headers={'Content-Type': 'application/json'}, data=json.dumps(jsonData))
        if response.status_code == 200:
            print(f"[{timestamp}] Webhook sent successfully")
        else:
            print(f"[{timestamp}] Failed to send webhook with status code: {response.status_code}")

    time.sleep(INTERVAL)
