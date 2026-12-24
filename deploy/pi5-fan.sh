#!/usr/bin/env bash
# Runs the case fan of a Raspberry Pi 5 at full speed all the time. Normally the
# firmware finds the fan at boot and controls it by temperature; on our Pi it did
# not, the fan stood still and the CPU reached 77 C. Full speed keeps it below 50 C.
# Changes /boot/firmware/config.txt once (copy in config.txt.bak-gestmq) and works
# after a reboot. A config.txt that already mentions cooling_fan is left alone, so
# your own settings stay: delete the two fan_temp lines for automatic control.
#   sudo bash deploy/pi5-fan.sh [config.txt]
set -euo pipefail

CONFIG="${1:-/boot/firmware/config.txt}"
MODEL="${GESTMQ_MODEL_FILE:-/proc/device-tree/model}"  # another file in tests

grep -aq 'Raspberry Pi 5' "$MODEL" 2>/dev/null || { echo "not a Raspberry Pi 5, fan settings skipped"; exit 0; }
[[ -f "$CONFIG" ]] || { echo "$CONFIG not found, fan settings skipped"; exit 0; }
if grep -q 'cooling_fan' "$CONFIG"; then
  echo "fan already set in $CONFIG"
  exit 0
fi
cp -p "$CONFIG" "$CONFIG.bak-gestmq"
cat >> "$CONFIG" <<'CONF'

[all]
# GestMQ: the case fan. The driver is switched on by hand, because the firmware
# does not always detect the fan at boot
dtparam=cooling_fan=on
# Full speed from 10 C up. Delete these two lines for automatic control
dtparam=fan_temp0=10000,fan_temp0_hyst=5000,fan_temp0_speed=255
dtparam=fan_temp1_speed=255,fan_temp2_speed=255,fan_temp3_speed=255
CONF
echo "fan set to full speed in $CONFIG, works after a reboot (sudo reboot)"
