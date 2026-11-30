"""LED client on the Raspberry Pi: one LED per lab group, driven by commands.

    python -m gestmq.clients.led            # GPIO through gpiozero
    python -m gestmq.clients.led --mock     # no hardware, actions only logged

Commands on ``gestmq/led/cmd``:
    {"action": "on" | "off" | "toggle"}            all LEDs
    {"action": "on" | "off" | "toggle", "led": 2}  one LED (0 = first pin)
    {"action": "blink", "led": 2, "times": 3}

Pins are BCM numbers from GESTMQ_LED_PINS (default 5,6,13,19 = physical pins
29, 31, 33, 35, with ground on pin 39 right next to them). Each LED needs a
220-330 ohm resistor in series. Without GPIO (laptop, container, missing
gpiozero) the client still runs and logs what it would do, so the rest of the
system never depends on the LEDs. At start every LED blinks once, in order,
which doubles as a wiring check.
"""

from __future__ import annotations

import argparse
import logging
import time

from ..config import BrokerSettings, env
from ..mqttio import setup_logging, stop_event
from .device import serve

log = logging.getLogger("gestmq.led")

NAME = "led"
BLINK_S = 0.15


class Leds:
    def __init__(self, pins: list[int], mock: bool = False) -> None:
        self.pins = pins
        self.leds = None
        self.state = [False] * len(pins)  # mock state, for the log
        if not mock:
            try:
                from gpiozero import LED

                self.leds = [LED(pin) for pin in pins]
            except Exception as exc:  # no gpiozero, no GPIO chip, pin busy...
                log.warning("GPIO not available (%s); LEDs are only logged", exc)
        log.info("LEDs on BCM pins %s (%s)", pins, "GPIO" if self.leds else "simulated")

    def _targets(self, index) -> list[int]:
        if index is None:
            return list(range(len(self.pins)))
        index = int(index)
        if not 0 <= index < len(self.pins):
            raise ValueError(f"no LED {index} (there are {len(self.pins)})")
        return [index]

    def apply(self, msg: dict) -> tuple[bool, str | None]:
        action = msg.get("action")
        try:
            targets = self._targets(msg.get("led"))
        except (TypeError, ValueError) as exc:
            return False, str(exc)
        times = max(1, min(int(msg.get("times", 2)), 10))
        if action not in ("on", "off", "toggle", "blink"):
            return False, f"unknown action {action!r}"
        for i in targets:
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
                led.blink(on_time=BLINK_S, off_time=BLINK_S, n=times, background=True)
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
            self.apply({"action": "on", "led": i})
            time.sleep(0.2)
            self.apply({"action": "off", "led": i})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=env("BROKER_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(env("BROKER_PORT", "1883")))
    parser.add_argument("--mock", action="store_true", help="no GPIO, only log")
    args = parser.parse_args(argv)

    setup_logging()
    pins = [int(p) for p in env("LED_PINS", "5,6,13,19").split(",") if p.strip()]
    leds = Leds(pins, mock=args.mock)
    leds.self_test()
    broker = BrokerSettings(host=args.host, port=args.port, keepalive=int(env("KEEPALIVE", "10")))
    serve(NAME, broker, leds.apply, stop_event())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
