#!/usr/bin/env bash
# Installs or updates GestMQ on the Raspberry Pi. Safe to run again after
# every change; `make deploy` on the laptop copies the code and runs it:
#   sudo bash deploy/install.sh [source_dir]
# Needs internet on the first run only (packages, Python wheels, model).
set -euo pipefail

SRC="$(cd "${1:-$(dirname "$0")/..}" && pwd)"
APP=/opt/gestmq
ETC=/etc/gestmq
MODEL_URL=https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task

[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }

echo "== [1/5] system packages"
# python3-picamera2: CSI camera (apt only, hence the venv with system packages)
# libgl1 + libglib2.0-0: OpenCV from pip; libegl1 + libgles2: mediapipe's native
# library links them even on CPU; libportaudio2: imported by mediapipe
packages=(mosquitto mosquitto-clients python3-venv libgl1 libglib2.0-0 libegl1 libgles2
          libportaudio2 rsync curl)
apt-cache show python3-picamera2 >/dev/null 2>&1 && packages+=(python3-picamera2)
missing=()
for p in "${packages[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p"); done
if (( ${#missing[@]} )); then
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${missing[@]}"
fi

echo "== [2/5] user and code in $APP"
id gestmq >/dev/null 2>&1 || \
  useradd --system --home-dir "$APP" --no-create-home --shell /usr/sbin/nologin gestmq
usermod -aG video gestmq
mkdir -p "$APP/models" "$ETC"
rsync -a --delete \
  --exclude .venv --exclude models --exclude .git \
  --exclude __pycache__ --exclude .pytest_cache \
  "$SRC"/ "$APP"/

echo "== [3/5] python environment"
# system python + system site packages, so the apt picamera2 is importable;
# versions pinned and hash-checked from uv.lock (deploy/requirements-pi.txt)
[[ -x "$APP/.venv/bin/python" ]] || python3 -m venv --system-site-packages "$APP/.venv"
"$APP/.venv/bin/pip" install -q --disable-pip-version-check --require-hashes \
  -r "$APP/deploy/requirements-pi.txt"
[[ -s "$APP/models/gesture_recognizer.task" ]] || \
  curl -fsSL -o "$APP/models/gesture_recognizer.task" "$MODEL_URL"
chown -R gestmq:gestmq "$APP"

echo "== [4/5] configuration and services"
install -m 0644 "$APP/deploy/mosquitto/gestmq.conf" /etc/mosquitto/conf.d/gestmq.conf
[[ -f "$ETC/gestmq.env" ]] || install -m 0644 "$APP/deploy/gestmq.env" "$ETC/gestmq.env"
install -m 0644 "$APP"/deploy/systemd/*.service "$APP"/deploy/systemd/*.target \
  "$APP"/deploy/systemd/*.timer /etc/systemd/system/
install -m 0755 "$APP/deploy/network/wifi-fallback.sh" /usr/local/sbin/gestmq-wifi-fallback
systemctl daemon-reload
systemctl enable -q mosquitto gestmq.target gestmq-wifi-fallback.timer
systemctl restart mosquitto
systemctl restart gestmq-detector gestmq-mapper gestmq-dashboard

echo "== [5/5] Wi-Fi access point profile"
if command -v nmcli >/dev/null; then
  bash "$APP/deploy/network/setup-ap.sh"
else
  echo "NetworkManager not found, skipping the AP profile"
fi

sleep 3
echo
systemctl --no-pager --lines=0 status mosquitto gestmq-detector gestmq-mapper gestmq-dashboard | grep -E '●|Active:' || true
host="$(hostname).local"
echo
echo "GestMQ is running:"
echo "  dashboard     http://$host:8080   (AP mode: http://10.42.0.1:8080)"
echo "  MQTT broker   $host:1883, WebSocket $host:9001"
echo "  laptop        make laptop BROKER=$host"
echo "  logs          journalctl -f -u gestmq-detector -u gestmq-mapper"
