"""Laptop client: turns commands into key presses and acknowledges them.

    python -m gestmq.clients.laptop --host gestmq.local
    python -m gestmq.clients.laptop --host localhost --dry-run   # no key presses

Slides: arrow keys (any presentation app). Media: play/pause and volume keys.

macOS: the terminal running this needs Accessibility permission
(System Settings > Privacy & Security > Accessibility), otherwise key presses
are silently ignored.
"""

from __future__ import annotations

import argparse
import logging

from ..config import BrokerSettings, env
from ..mqttio import setup_logging, stop_event
from .device import serve

log = logging.getLogger("gestmq.laptop")

NAME = "laptop"
KEYS = {
    "next_slide": "right",
    "prev_slide": "left",
    "play_pause": "media_play_pause",
    "volume_up": "media_volume_up",
    "volume_down": "media_volume_down",
}
SESSION_EXPIRY_S = 60  # keep our queue at the broker through short Wi-Fi drops


def make_executor(dry_run: bool):
    """Returns execute(command) -> (ok, error)."""
    keyboard = key_names = None
    if not dry_run:
        from pynput.keyboard import Controller, Key

        keyboard = Controller()
        key_names = Key

    def execute(msg: dict) -> tuple[bool, str | None]:
        action = msg.get("action")
        key = KEYS.get(action)
        if key is None:
            return False, f"unknown action {action!r}"
        if keyboard is None:
            log.info("[dry run] would press %s", key)
            return True, None
        code = getattr(key_names, key, None)
        if code is None:
            return False, f"key {key} not available on this system"
        keyboard.tap(code)
        return True, None

    return execute


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=env("BROKER_HOST", "gestmq.local"))
    parser.add_argument("--port", type=int, default=int(env("BROKER_PORT", "1883")))
    parser.add_argument("--dry-run", action="store_true", help="log actions instead of pressing keys")
    args = parser.parse_args(argv)

    setup_logging()
    broker = BrokerSettings(host=args.host, port=args.port, keepalive=int(env("KEEPALIVE", "10")))
    serve(NAME, broker, make_executor(args.dry_run), stop_event(), session_expiry_s=SESSION_EXPIRY_S)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
