#!/usr/bin/env bash
# Saves a Wi-Fi network the Pi joins by itself, e.g. a phone hotspot, WITHOUT
# switching to it now, so an SSH session over the current Wi-Fi survives. It gets
# a higher priority than the other saved networks: when both are in range, the Pi
# picks this one. Address by DHCP from the phone (iPhone: 172.20.10.x).
#   sudo bash deploy/network/add-wifi.sh "SSID" "password" [profile-name] [address/prefix]
# A password of "-" is read from standard input, so it stays out of the shell
# history. An address such as 192.168.1.210/24 is added next to the DHCP one: the
# Pi is always reachable there on that network and still works on a different one.
# Switch right away (drops a Wi-Fi SSH session!):  sudo nmcli connection up hotspot
# Turn the hotspot on before the Pi boots: the fallback timer starts the Pi's own
# AP 45 s after boot when no known network is connected, and then stays on it.
set -euo pipefail

usage="usage: sudo bash add-wifi.sh SSID PASSWORD [profile-name] [address/prefix]"
[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }
SSID="${1:?$usage}"
PSK="${2:?$usage}"
NAME="${3:-hotspot}"
ADDRESS="${4:-}"
if [[ "$PSK" == - ]]; then IFS= read -r PSK || true; fi
(( ${#PSK} >= 8 )) || { echo "password must have at least 8 characters" >&2; exit 1; }

if nmcli -t -f NAME connection show | grep -qxF -- "$NAME"; then
  nmcli connection delete -- "$NAME" >/dev/null
fi
nmcli connection add type wifi ifname wlan0 con-name "$NAME" ssid "$SSID" \
  connection.autoconnect yes connection.autoconnect-priority 50 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PSK" \
  ipv4.method auto ipv4.addresses "$ADDRESS" ipv6.method auto >/dev/null
echo "saved profile $NAME for SSID $SSID (priority 50)${ADDRESS:+, fixed address $ADDRESS}"
echo "the Pi joins it on the next boot, or now: sudo nmcli connection up $NAME"
