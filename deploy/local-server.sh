#!/usr/bin/env bash
# The whole GestMQ stack on the laptop, reachable from the network: plan B when
# the Pi fails, and a server for testing the student kit on Windows VMs before
# the Pi is ready. Ctrl+C stops everything.
#   make server-local                 (GESTMQ_CAMERA=none: no detector camera)
# macOS may ask once whether python and mosquitto may accept connections: allow.
set -euo pipefail
cd "$(dirname "$0")/.."

MOSQUITTO="$(command -v mosquitto || echo /opt/homebrew/opt/mosquitto/sbin/mosquitto)"
EMBED_URL=$(sed -n 's/^EMBED_URL=//p' deploy/install.sh)
EMBED_SHA256=$(sed -n 's/^EMBED_SHA256=//p' deploy/install.sh)
embed="dist/cache/$(basename "$EMBED_URL")"
mkdir -p dist/cache

if ! echo "$EMBED_SHA256  $embed" | shasum -a 256 -c --status 2>/dev/null; then
  echo "downloading the Windows Python for the kit..."
  curl -fsSL -o "$embed" "$EMBED_URL" || true
  echo "$EMBED_SHA256  $embed" | shasum -a 256 -c --status 2>/dev/null || { echo "no embedded Python, plain kit only"; rm -f "$embed"; }
fi
uv run python -m gestmq.tools.build_kit dist/kit --python-embed "$embed" --lab-config deploy/lab.json

conf="$(mktemp)"
printf 'listener 1883\nprotocol mqtt\nlistener 9001\nprotocol websockets\nallow_anonymous true\n' > "$conf"
export GESTMQ_BROKER_HOST=localhost GESTMQ_LAB_CONFIG=deploy/lab.json PYTHONUNBUFFERED=1
trap 'trap - INT TERM EXIT; kill 0 2>/dev/null; rm -f "$conf"' INT TERM EXIT

"$MOSQUITTO" -c "$conf" &
sleep 1
[[ "${GESTMQ_CAMERA:-}" == none ]] || uv run python -m gestmq.detector &
uv run python -m gestmq.mapper &
uv run python -m gestmq.lab &
uv run python -m gestmq.clients.led --mock &
uv run python -m gestmq.web --bind 0.0.0.0 --kit dist/kit &

sleep 3
echo
echo "GestMQ on this laptop. Addresses for the lab PCs / VMs:"
for ifc in en0 en1 en5 en6 en7 bridge100; do
  ip=$(ipconfig getifaddr "$ifc" 2>/dev/null || true)
  [[ -n "$ip" ]] && echo "  $ifc: http://$ip:8080/kit/   lab view: http://$ip:8080/lab.html"
done
echo "Ctrl+C stops everything."
wait
