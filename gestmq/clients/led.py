"""LED client on the Raspberry Pi: LEDs for the lab groups, driven by commands.

    python -m gestmq.clients.led            # GPIO through gpiozero
    python -m gestmq.clients.led --mock     # no hardware, actions only logged

Commands on ``gestmq/led/cmd``; ``led`` is a group's channel (0 = first group):
    {"action": "on" | "off" | "toggle"}            every LED
    {"action": "on" | "off" | "toggle", "led": 2}  the LEDs of channel 2
    {"action": "blink", "led": 2, "times": 3}      ...blinking, in turn when there are two
    {"action": "blink", "led": 2, "part": 1}       only the second LED of channel 2

Pins are BCM numbers from GESTMQ_LED_PINS, GESTMQ_LED_PER_GROUP of them per
channel, in order. One LED per group (default): 5,6,13,19 = physical pins 29,
31, 33, 35, ground on pin 39; each LED needs a 220-330 ohm resistor in series.
An 8-LED module (two per group: task 2 and task 3) has its resistors on board:
5,6,13,19,26,12,16,20 with GESTMQ_LED_PER_GROUP=2. GESTMQ_LED_ACTIVE_HIGH=false
for a module with a common anode (VCC to 3.3 V, an LED lights when its pin is low).
``part`` beyond the channel's LEDs wraps around, so the lab server can always
name a task's LED. Without GPIO (laptop, container, missing gpiozero) the client
still runs and logs what it would do, so the rest of the system never depends on
the LEDs. At start every LED lights once, in pin order, which doubles as a
wiring check.
"""

from __future__ import annotations

import argparse
import logging
import threading
import time

from ..config import BrokerSettings, env
from ..mqttio import setup_logging, stop_event
from .device import serve

log = logging.getLogger("gestmq.led")

NAME = "led"
BLINK_S = 0.15


def channels_of(pins: list[int], per_group: int) -> list[list[int]]:
    """Pin indexes per channel: per_group consecutive pins each; a remainder is ignored."""
    per_group = max(1, per_group)
    count = len(pins) // per_group
    if len(pins) % per_group:
        log.warning("%d pins do not split into groups of %d; ignoring the last %d",
                    len(pins), per_group, len(pins) % per_group)
    return [list(range(i * per_group, (i + 1) * per_group)) for i in range(count)]


class Leds:
    def __init__(self, pins: list[int], mock: bool = False, *, per_group: int = 1,
                 active_high: bool = True) -> None:
        self.pins = pins
        self.channels = channels_of(pins, per_group)
        self.leds = None
        self.state = [False] * len(pins)  # mock state, for the log
        if not mock:
            try:
                from gpiozero import LED

                self.leds = [LED(pin, active_high=active_high) for pin in pins]
            except Exception as exc:  # no gpiozero, no GPIO chip, pin busy...
                log.warning("GPIO not available (%s); LEDs are only logged", exc)
        log.info("LEDs on BCM pins %s, %d per group, lit when %s (%s)", pins, max(1, per_group),
                 "high" if active_high else "low", "GPIO" if self.leds else "simulated")

    def _targets(self, channel, part) -> list[int]:
        if channel is None:
            return [i for ch in self.channels for i in ch]
        channel = int(channel)
        if not 0 <= channel < len(self.channels):
            raise ValueError(f"no LED {channel} (there are {len(self.channels)})")
        leds = self.channels[channel]
        return leds if part is None else [leds[int(part) % len(leds)]]

    def apply(self, msg: dict) -> tuple[bool, str | None]:
        action = msg.get("action")
        try:
            targets = self._targets(msg.get("led"), msg.get("part"))
        except (TypeError, ValueError) as exc:
            return False, str(exc)
        times = max(1, min(int(msg.get("times", 2)), 10))
        if action not in ("on", "off", "toggle", "blink"):
            return False, f"unknown action {action!r}"
        for n, i in enumerate(targets):
            if action == "blink":
                self.state[i] = False
            elif action == "toggle":
                self.state[i] = not self.state[i]
            else:
                self.state[i] = action == "on"
            if self.leds is None:
                continue
            led = self.leds[i]
            if action == "blink":
                # the LEDs of one channel take turns, so a pair reads as one signal
                def start(led=led) -> None:
                    led.blink(on_time=BLINK_S, off_time=BLINK_S, n=times, background=True)

                if n and len(targets) <= 2:
                    threading.Timer(BLINK_S * n, start).start()
                else:
                    start()
            elif action == "toggle":
                led.toggle()
            elif action == "on":
                led.on()
            else:
                led.off()
        log.info("LED %s %s -> %s", targets, action, "".join("#" if on else "." for on in self.state))
        return True, None

    def self_test(self) -> None:
        for i in range(len(self.pins)):
            self.apply({"action": "on", "led": self._channel_of(i), "part": self._part_of(i)})
            time.sleep(0.2)
            self.apply({"action": "off", "led": self._channel_of(i), "part": self._part_of(i)})

    def _channel_of(self, pin_index: int) -> int:
        return next(c for c, ch in enumerate(self.channels) if pin_index in ch)

    def _part_of(self, pin_index: int) -> int:
        return self.channels[self._channel_of(pin_index)].index(pin_index)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=env("BROKER_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(env("BROKER_PORT", "1883")))
    parser.add_argument("--mock", action="store_true", help="no GPIO, only log")
    args = parser.parse_args(argv)

    setup_logging()
    pins = [int(p) for p in env("LED_PINS", "5,6,13,19").split(",") if p.strip()]
    leds = Leds(pins, mock=args.mock, per_group=int(env("LED_PER_GROUP", "1")),
                active_high=env("LED_ACTIVE_HIGH", "true").strip().lower() not in ("0", "false", "no"))
    leds.self_test()
    broker = BrokerSettings(host=args.host, port=args.port, keepalive=int(env("KEEPALIVE", "10")))
    serve(NAME, broker, leds.apply, stop_event())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
