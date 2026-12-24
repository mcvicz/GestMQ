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
# Python for lab PCs without Python (student kit for Windows), checked by hash
EMBED_URL=https://www.python.org/ftp/python/3.13.9/python-3.13.9-embed-amd64.zip
EMBED_SHA256=91d828c2da3a029b41699e918674a0cb379c02cf20dab9c501306885f837402a
# CPUs without AES (Raspberry Pi 4): uv-managed Python for MediaPipe 0.10.18
UV_VERSION=0.13.13
PY312=3.12.16

[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }

echo "== [1/6] system packages"
# python3-picamera2: CSI camera (apt only, hence the venv with system packages)
# python3-gpiozero + python3-lgpio: LEDs (the Pi 5 needs lgpio)
# libgl1 + libglib2.0-0: OpenCV from pip; libegl1 + libgles2: mediapipe's native
# library links them even on CPU; libportaudio2: imported by mediapipe
packages=(mosquitto mosquitto-clients python3-venv libgl1 libglib2.0-0 libegl1 libgles2
          libportaudio2 rsync curl)
for optional in python3-picamera2 python3-gpiozero python3-lgpio; do
  apt-cache show "$optional" >/dev/null 2>&1 && packages+=("$optional")
done
missing=()
for p in "${packages[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p"); done
if (( ${#missing[@]} )); then
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${missing[@]}"
fi

echo "== [2/6] user and code in $APP"
id gestmq >/dev/null 2>&1 || \
  useradd --system --home-dir "$APP" --no-create-home --shell /usr/sbin/nologin gestmq
usermod -aG video gestmq
getent group gpio >/dev/null && usermod -aG gpio gestmq
mkdir -p "$APP/models" "$APP/cache" "$ETC"
rsync -a --delete \
  --exclude .venv --exclude .uv --exclude python --exclude models --exclude cache --exclude .git \
  --exclude __pycache__ --exclude .pytest_cache --exclude dashboard/kit --exclude dist --exclude .DS_Store \
  "$SRC"/ "$APP"/

echo "== [3/6] python environment"
if grep -qw aes /proc/cpuinfo; then
  # system python + system site packages, so the apt picamera2 is importable;
  # versions pinned and hash-checked from uv.lock (deploy/requirements-pi.txt)
  want=system
else
  # no AES in the CPU (Raspberry Pi 4): MediaPipe 1.x dies there with SIGILL, so a
  # uv-managed Python 3.12 with MediaPipe 0.10.18 (deploy/requirements-pi4.txt);
  # the camera then goes through rpicam-vid, since picamera2 is built for the
  # system Python only
  want=py312
fi
previous="$(cat "$APP/.venv/.gestmq-python" 2>/dev/null || true)"
[[ "$previous" == "$want" ]] || rm -rf "$APP/.venv"
if [[ "$want" == system ]]; then
  [[ -x "$APP/.venv/bin/python" ]] || python3 -m venv --system-site-packages "$APP/.venv"
  "$APP/.venv/bin/pip" install -q --disable-pip-version-check --require-hashes \
    -r "$APP/deploy/requirements-pi.txt"
else
  [[ -x "$APP/.uv/bin/uv" ]] || { python3 -m venv "$APP/.uv" &&
    "$APP/.uv/bin/pip" install -q --disable-pip-version-check "uv==$UV_VERSION"; }
  export UV_PYTHON_INSTALL_DIR="$APP/python" UV_CACHE_DIR="$APP/cache/uv"
  "$APP/.uv/bin/uv" python install -q "$PY312"
  [[ -x "$APP/.venv/bin/python" ]] || \
    "$APP/.uv/bin/uv" venv -q --python "$PY312" --python-preference only-managed "$APP/.venv"
  "$APP/.uv/bin/uv" pip install -q --python "$APP/.venv/bin/python" --require-hashes \
    -r "$APP/deploy/requirements-pi4.txt"
fi
echo "$want" > "$APP/.venv/.gestmq-python"
echo "python: $want ($("$APP/.venv/bin/python" -V))"
[[ -s "$APP/models/gesture_recognizer.task" ]] || \
  curl -fsSL -o "$APP/models/gesture_recognizer.task" "$MODEL_URL"

echo "== [4/6] student kit (http://<pi>:8080/kit/)"
[[ -f "$ETC/lab.json" ]] || install -m 0644 "$APP/deploy/lab.json" "$ETC/lab.json"
embed="$APP/cache/$(basename "$EMBED_URL")"
if ! echo "$EMBED_SHA256  $embed" | sha256sum -c --status 2>/dev/null; then
  curl -fsSL -o "$embed.part" "$EMBED_URL" && mv "$embed.part" "$embed" || rm -f "$embed.part"
  echo "$EMBED_SHA256  $embed" | sha256sum -c --status 2>/dev/null || \
    { echo "embedded Python missing or hash mismatch: only the plain kit is built"; rm -f "$embed"; }
fi
(cd "$APP" && .venv/bin/python -m gestmq.tools.build_kit dashboard/kit \
  --python-embed "$embed" --lab-config "$ETC/lab.json")
chown -R gestmq:gestmq "$APP"

echo "== [5/6] configuration and services"
install -m 0644 "$APP/deploy/mosquitto/gestmq.conf" /etc/mosquitto/conf.d/gestmq.conf
if [[ -f "$ETC/gestmq.env" ]]; then
  # add settings introduced by newer versions, keep the user's values
  while IFS= read -r line; do
    if [[ "$line" == GESTMQ_*=* ]] && ! grep -q "^${line%%=*}=" "$ETC/gestmq.env"; then
      echo "$line" >> "$ETC/gestmq.env"
    fi
  done < "$APP/deploy/gestmq.env"
else
  install -m 0644 "$APP/deploy/gestmq.env" "$ETC/gestmq.env"
fi
# camera rate per board: a Pi 4 keeps up with ~10 fps, so it asks for 15; a Pi 5 for 30.
# Set on a new install and when the SD card moved to the other kind of board.
if [[ "$previous" != "$want" ]]; then
  fps=30; [[ "$want" == py312 ]] && fps=15
  if grep -q '^GESTMQ_CAMERA_FPS=' "$ETC/gestmq.env"; then
    sed -i "s/^GESTMQ_CAMERA_FPS=.*/GESTMQ_CAMERA_FPS=$fps/" "$ETC/gestmq.env"
  else
    echo "GESTMQ_CAMERA_FPS=$fps" >> "$ETC/gestmq.env"
  fi
  echo "board changed (${previous:-new install} -> $want): GESTMQ_CAMERA_FPS=$fps"
fi
install -m 0644 "$APP"/deploy/systemd/*.service "$APP"/deploy/systemd/*.target \
  "$APP"/deploy/systemd/*.timer /etc/systemd/system/
install -m 0755 "$APP/deploy/network/wifi-fallback.sh" /usr/local/sbin/gestmq-wifi-fallback
systemctl daemon-reload
systemctl enable -q mosquitto gestmq.target gestmq-wifi-fallback.timer
systemctl restart mosquitto
# USB camera driver: drop damaged frames (applies now if no camera is in use, else after a restart)
install -m 0644 "$APP/deploy/usb-camera.conf" /etc/modprobe.d/gestmq-usb-camera.conf
if [[ "$(cat /sys/module/uvcvideo/parameters/nodrop 2>/dev/null)" == 1 ]]; then
  systemctl stop gestmq-detector
  modprobe -r uvcvideo 2>/dev/null && modprobe uvcvideo && sleep 2 || echo "uvcvideo is busy: restart the Pi to apply usb-camera.conf"
fi
systemctl restart gestmq-detector gestmq-mapper gestmq-lab gestmq-led gestmq-dashboard

echo "== [6/6] fan and Wi-Fi"
bash "$APP/deploy/pi5-fan.sh"
if command -v nmcli >/dev/null; then
  install -m 0644 "$APP/deploy/network/wifi-powersave.conf" \
    /etc/NetworkManager/conf.d/gestmq-wifi-powersave.conf
  nmcli general reload conf  # reads the settings only, the current connection stays up
  bash "$APP/deploy/network/setup-ap.sh"
else
  echo "NetworkManager not found, skipping the AP profile"
fi

sleep 3
echo
systemctl --no-pager --lines=0 status mosquitto gestmq-detector gestmq-mapper gestmq-lab \
  gestmq-led gestmq-dashboard | grep -E '●|Active:' || true
host="$(hostname).local"
echo
echo "GestMQ is running ($(hostname -I 2>/dev/null | xargs)):"
echo "  dashboard     http://$host:8080          (AP mode: http://10.42.0.1:8080)"
echo "  lab view      http://$host:8080/lab.html"
echo "  student kit   http://$host:8080/kit/"
echo "  MQTT broker   $host:1883, WebSocket $host:9001"
echo "  laptop        make laptop BROKER=$host"
echo "  logs          journalctl -f -u gestmq-detector -u gestmq-mapper -u gestmq-lab"
