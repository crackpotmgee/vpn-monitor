#!/bin/bash

echo "[vpn-monitor] Starting vpn-monitoring"
python3 /monitor.py | while IFS= read -r line; do
    echo "$line"
done &

echo "[vpn-monitor] Starting Transmission Monitoring"
python3 /checkTransmission.py | while IFS= read -r line; do
    echo "$line"
done &

# Wait for background jobs so the script doesn’t exit immediately
wait

