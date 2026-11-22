"""Laptop client: turns slide commands into arrow key presses and acknowledges them.

    python -m gestmq.clients.laptop --host gestmq.local
    python -m gestmq.clients.laptop --host localhost --dry-run   # no key presses

macOS: the terminal running this needs Accessibility permission
(System Settings > Privacy & Security > Accessibility), otherwise key presses
are silently ignored.
"""

from __future__ import annotations

import argparse
import logging

from .. import protocol
from ..config import BrokerSettings, env
from ..mqttio import Service, publish_properties, setup_logging, stop_event

log = logging.getLogger("gestmq.laptop")

NAME = "laptop"
KEYS = {"next_slide": "right", "prev_slide": "left"}
SESSION_EXPIRY_S = 60  # keep our queue at the broker through short Wi-Fi drops


def make_executor(dry_run: bool):
    """Returns execute(action) -> (ok, error)."""
    keyboard = key_names = None
    if not dry_run:
        from pynput.keyboard import Controller, Key

        keyboard = Controller()
        key_names = Key

    def execute(action: str) -> tuple[bool, str | None]:
        key = KEYS.get(action)
        if key is None:
            return False, f"unknown action {action!r}"
        if keyboard is None:
            log.info("[dry run] would press %s", key)
        else:
            keyboard.tap(getattr(key_names, key))
        return True, None

    return execute


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=env("BROKER_HOST", "gestmq.local"))
    parser.add_argument("--port", type=int, default=int(env("BROKER_PORT", "1883")))
    parser.add_argument("--dry-run", action="store_true", help="log actions instead of pressing keys")
    args = parser.parse_args(argv)

    setup_logging()
    stop = stop_event()
    execute = make_executor(args.dry_run)
    done = protocol.Recent()  # cmd id -> (ok, error), to re-ack duplicates without re-running

    def on_cmd(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg is None:
            return
        cmd_id = msg.get("id")
        if cmd_id in done:
            ok, error = done.get(cmd_id)
            log.info("duplicate command %s, acknowledging again", cmd_id)
        else:
            ok, error = execute(msg.get("action"))
            done.put(cmd_id, (ok, error))
            log.info("%s %s -> ok=%s", cmd_id, msg.get("action"), ok)

        response_topic = getattr(message.properties, "ResponseTopic", None) or protocol.ack_topic(NAME)
        correlation = getattr(message.properties, "CorrelationData", None)
        properties = publish_properties(CorrelationData=correlation) if correlation else None
        fields = {"id": cmd_id, "ok": ok}
        if error:
            fields["error"] = error
        service.publish(response_topic, protocol.encode(NAME, **fields), protocol.QOS_EVENT,
                        properties=properties)

    broker = BrokerSettings(host=args.host, port=args.port, keepalive=int(env("KEEPALIVE", "10")))
    service = Service(NAME, broker, session_expiry_s=SESSION_EXPIRY_S)
    service.subscribe(protocol.cmd_topic(NAME), protocol.QOS_EVENT, on_cmd)
    service.start()
    log.info("waiting for commands from %s:%s", args.host, args.port)
    stop.wait()
    service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
