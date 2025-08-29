#!/bin/bash

CONTAINER="${CONTAINER:-openvpn-client}"
WEBHOOK_URL="${WEBHOOK_URL:-http://localhost:8080/webhook}"
INTERVAL="${INTERVAL:-60}"   # default to 60s if not set
FILE_PATH="/data/status.json"

echo "[vpn-monitor] Monitoring container: $CONTAINER"
echo "[vpn-monitor] Webhook URL: $WEBHOOK_URL"
echo "[vpn-monitor] Interval: ${INTERVAL}s"

while true; do
  timestamp=$(date +"%Y-%m-%d %H:%M:%S")
  health=$(docker inspect --format='{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo "unknown")
  
  echo "[$timestamp] [$CONTAINER] Health status: $health"
  jsonData="{\"container\":\"$CONTAINER\",\"status\":\"$health\",\"executionDate\":\"$timestamp\"}"

  if [ -f "$FILE_PATH" ]; then
    lastStatus=$(jq -r '.status' "$FILE_PATH" 2>/dev/null || echo "unknown")
    lastExecution=$(jq -r '.executionDate' "$FILE_PATH" 2>/dev/null || echo "$timestamp")
    lastExecEpoch=$(date -d "$lastExecution" +%s)
  else
    lastStatus="unknown"
    lastExecEpoch=0
  fi
  # Current time in epoch seconds
  currentEpoch=$(date +%s)

  # 10 intervals in seconds
  tenIntervals=$(( INTERVAL * 10 ))

  # Save the new state
  echo "$jsonData" > "$FILE_PATH"

  if [ "$lastStatus" != "$health" ] || [ $((currentEpoch - lastExecEpoch)) -ge $tenIntervals ]; then
    echo "[$timestamp] [$CONTAINER] Health status changed from '$lastStatus' to '$health'"

    # Send webhook
    echo "[$timestamp] [$CONTAINER] Sending webhook..."
    if curl -s -X POST "$WEBHOOK_URL" \
         -H "Content-Type: application/json" \
         -d "$jsonData"; then
      echo "[$timestamp] Webhook sent successfully"
    else
      echo "[$timestamp] Failed to send webhook"
    fi
  fi

  sleep "$INTERVAL"
done
