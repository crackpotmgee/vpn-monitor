#!/bin/bash

# Define the environment variables
export OPEN_VPN_CONFIG_PATH="./testClient.ovpn"
export ZERO_TIME_IN_MINUTES="5"
export INTERVAL="10"
export TRANSMISSION_STATUS_ENDPOINT="http://localhost:8123/webhook"
export TRANSMISSION_URL="http://localhost:9091"
export AUTH_JSON_PATH="./auth.json"
export SERVERS_JSON_PATH="./servers.json"
