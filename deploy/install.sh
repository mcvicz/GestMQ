#!/usr/bin/env bash
# Installs or updates GestMQ on the Raspberry Pi. Safe to run again after
# every change; `make deploy` on the laptop copies the code and runs it:
#   sudo bash deploy/install.sh [source_dir]
set -euo pipefail

SRC="$(cd "${1:-$(dirname "$0")/..}" && pwd)"
APP=/opt/gestmq
ETC=/etc/gestmq
MODEL_URL=https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
# the interpreter must be readable by the service user, so not under /root
export UV_PYTHON_INSTALL_DIR="$APP/python"
export UV_CACHE_DIR=/var/cache/gestmq-uv

[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }

echo "== system packages"
# libgl1 + libglib2.0-0: OpenCV from pip; libportaudio2: imported by mediapipe
packages=(mosquitto mosquitto-clients libgl1 libglib2.0-0 libportaudio2 rsync curl)
missing=()
for p in "${packages[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p"); done
if (( ${#missing[@]} )); then
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${missing[@]}"
fi
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi

echo "== user and code"
id gestmq >/dev/null 2>&1 || \
  useradd --system --home-dir "$APP" --no-create-home --shell /usr/sbin/nologin --groups video gestmq
mkdir -p "$APP/models" "$ETC"
rsync -a --delete \
  --exclude .venv --exclude python --exclude models --exclude .git \
  --exclude __pycache__ --exclude .pytest_cache \
  "$SRC"/ "$APP"/

echo "== python environment"
cd "$APP"
uv sync --frozen --no-dev --extra detector
[[ -s models/gesture_recognizer.task ]] || curl -fsSL -o models/gesture_recognizer.task "$MODEL_URL"
chown -R gestmq:gestmq "$APP"

echo "== configuration and services"
install -m 0644 deploy/mosquitto/gestmq.conf /etc/mosquitto/conf.d/gestmq.conf
[[ -f "$ETC/gestmq.env" ]] || install -m 0644 deploy/gestmq.env "$ETC/gestmq.env"
install -m 0644 deploy/systemd/*.service deploy/systemd/*.target deploy/systemd/*.timer /etc/systemd/system/
install -m 0755 deploy/network/wifi-fallback.sh /usr/local/sbin/gestmq-wifi-fallback
systemctl daemon-reload
systemctl enable mosquitto gestmq.target gestmq-wifi-fallback.timer
systemctl restart mosquitto
systemctl restart gestmq-detector gestmq-mapper
sleep 3
systemctl --no-pager --lines=5 status gestmq-detector gestmq-mapper || true
