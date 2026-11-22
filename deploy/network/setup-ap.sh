#!/usr/bin/env bash
# Creates the Pi's own Wi-Fi network "GestMQ" (NetworkManager profile gestmq-ap).
# It is NOT activated here, so an SSH session over Wi-Fi survives; the
# gestmq-wifi-fallback timer brings it up at boot when no known Wi-Fi is around.
# An existing profile is kept (it may be the network you are connected over);
# FORCE=1 recreates it, e.g. to change the password.
#   sudo bash deploy/network/setup-ap.sh [password]
# Activate by hand (drops a Wi-Fi SSH session!):  sudo nmcli connection up gestmq-ap
set -euo pipefail

SSID=GestMQ
PSK="${1:-${GESTMQ_AP_PSK:-gestmq-demo}}"  # WPA2 needs 8-63 characters
[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }
(( ${#PSK} >= 8 )) || { echo "password must have at least 8 characters" >&2; exit 1; }

if nmcli -t -f NAME connection show | grep -qx gestmq-ap; then
  if [[ "${FORCE:-0}" != 1 ]]; then
    echo "AP profile gestmq-ap already exists (FORCE=1 to recreate)"
    exit 0
  fi
  nmcli connection delete gestmq-ap >/dev/null
fi
# band bg = 2.4 GHz so an ESP32 can join; shared = Pi is 10.42.0.1 and runs DHCP;
# rsn + ccmp = WPA2 only (macOS sometimes refuses the WPA/WPA2 mix)
nmcli connection add type wifi ifname wlan0 con-name gestmq-ap ssid "$SSID" \
  autoconnect no \
  802-11-wireless.mode ap 802-11-wireless.band bg \
  ipv4.method shared ipv4.addresses 10.42.0.1/24 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PSK" \
  wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp
echo "AP profile ready: SSID $SSID, Pi at 10.42.0.1"
