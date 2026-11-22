#!/usr/bin/env bash
# Run by gestmq-wifi-fallback.timer after boot: if Wi-Fi did not join a known
# network, start the Pi's own AP so the laptop can connect anywhere.
set -euo pipefail

if nmcli -t -f TYPE,STATE device | grep -q '^wifi:connected'; then
  echo "Wi-Fi connected, AP not needed"
  exit 0
fi
if ! nmcli -t -f NAME connection show | grep -qx gestmq-ap; then
  echo "no gestmq-ap profile (run deploy/network/setup-ap.sh)" >&2
  exit 1
fi
echo "no known Wi-Fi, starting AP gestmq-ap"
nmcli connection up gestmq-ap
