#!/usr/bin/env bash
# Run by gestmq-wifi-fallback.timer 45 s after boot. Starts the Pi's own AP only
# when no saved Wi-Fi network is in range. A known network that is merely slow to
# join (weak signal, slow DHCP, a phone hotspot that just appeared) gets three
# more chances first, because once the AP is up the Pi stays on it until reboot.
set -euo pipefail

connected() { nmcli -t -f TYPE,STATE device | grep -q '^wifi:connected$'; }

# SSIDs of the saved client profiles (not the Pi's own AP)
known_ssids() {
  nmcli -t -f NAME,TYPE connection show | while IFS=: read -r name type; do
    [[ "$type" == 802-11-wireless && "$name" != gestmq-ap ]] || continue
    nmcli -g 802-11-wireless.ssid connection show "$name" 2>/dev/null || true
  done
}

# the first saved SSID that a fresh scan can see, or nothing
known_in_range() {
  local seen ssid
  seen="$(nmcli -t -f SSID device wifi list --rescan yes 2>/dev/null || true)"
  while IFS= read -r ssid; do
    if [[ -n "$ssid" ]] && grep -qxF -- "$ssid" <<<"$seen"; then
      echo "$ssid"
      return 0
    fi
  done < <(known_ssids)
  return 0
}

for attempt in 1 2 3; do
  if connected; then
    echo "Wi-Fi connected, AP not needed"
    exit 0
  fi
  ssid="$(known_in_range)"
  if [[ -z "$ssid" ]]; then
    echo "no saved Wi-Fi network in range"
    break
  fi
  echo "saved network '$ssid' in range, joining it (attempt $attempt of 3)"
  nmcli device connect wlan0 >/dev/null 2>&1 || true
  sleep 20
done

if connected; then
  echo "Wi-Fi connected, AP not needed"
  exit 0
fi
if ! nmcli -t -f NAME connection show | grep -qx gestmq-ap; then
  echo "no gestmq-ap profile (run deploy/network/setup-ap.sh)" >&2
  exit 1
fi
echo "starting AP gestmq-ap"
nmcli connection up gestmq-ap
