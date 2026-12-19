"""Collects the lab PCs' check reports (sprawdz.bat) from the broker and prints them.

    python -m gestmq.tools.preflight [--host BROKER] [--clear]

Each PC that ran sprawdz.bat left a retained report on gestmq/preflight/<pc>.
This prints one line per PC and the details of everything that was not OK.
--clear removes the stored reports (before a fresh round of checks).
"""

from __future__ import annotations

import argparse
import json
import threading
import time

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from ..config import env

TOPIC = "gestmq/preflight/"


def collect(host: str, port: int, wait_s: float = 2.0) -> dict[str, dict]:
    reports: dict[str, dict] = {}
    done = threading.Event()

    def on_connect(client, userdata, flags, reason, properties):
        client.subscribe(TOPIC + "#", 1)

    def on_message(client, userdata, message):
        if not message.payload:
            return
        try:
            reports[message.topic[len(TOPIC):]] = json.loads(message.payload)
        except ValueError:
            pass

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="gestmq-preflight", protocol=mqtt.MQTTv5)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port, keepalive=10)
    client.loop_start()
    done.wait(wait_s)  # retained messages arrive right after subscribing
    client.disconnect()
    client.loop_stop()
    return reports


def render(reports: dict[str, dict]) -> str:
    if not reports:
        return "No reports yet: run sprawdz.bat on the lab PCs."
    lines = []
    for pc in sorted(reports):
        r = reports[pc]
        results = r.get("results", [])
        bad = [x for x in results if x[0] != "OK"]
        fails = sum(1 for x in bad if x[0] != "UWAGA")
        when = time.strftime("%H:%M:%S", time.localtime(r.get("ts", 0) / 1000))
        verdict = "READY" if not bad else ("BROKEN" if fails else "WARNINGS")
        lines.append(f"{pc:<20} {verdict:<9} group {r.get('group') or '?':<4} server {r.get('server')}  at {when}")
        for status, what, details in bad:
            lines.append(f"    [{status}] {what}: {details}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=env("BROKER_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(env("BROKER_PORT", "1883")))
    parser.add_argument("--clear", action="store_true", help="remove the stored reports")
    args = parser.parse_args(argv)
    reports = collect(args.host, args.port)
    if args.clear:
        client = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
        client.connect(args.host, args.port)
        client.loop_start()
        for pc in reports:
            client.publish(TOPIC + pc, b"", qos=1, retain=True).wait_for_publish(2)
        client.disconnect()
        client.loop_stop()
        print(f"removed {len(reports)} reports")
        return 0
    print(render(reports))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
