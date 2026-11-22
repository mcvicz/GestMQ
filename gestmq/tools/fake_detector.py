"""Publishes scripted gesture events, to test the mapper and clients without a camera.

    python -m gestmq.tools.fake_detector --host localhost --gestures Thumb_Up,Thumb_Down
"""

from __future__ import annotations

import argparse
import itertools
import logging
import time

from .. import protocol
from ..config import BrokerSettings, env
from ..mqttio import Service, setup_logging, stop_event

log = logging.getLogger("gestmq.fake_detector")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=env("BROKER_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(env("BROKER_PORT", "1883")))
    parser.add_argument("--gestures", default="Thumb_Up,Thumb_Down")
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between gestures")
    parser.add_argument("--count", type=int, default=0, help="stop after N gestures (0 = never)")
    args = parser.parse_args(argv)

    setup_logging()
    stop = stop_event()
    service = Service("fake-detector", BrokerSettings(args.host, args.port, 10))
    service.start()
    if not service.connected.wait(10):
        log.error("broker %s:%s not reachable", args.host, args.port)
        service.client.loop_stop()
        return 1

    run = protocol.new_run_id()
    gestures = itertools.cycle(args.gestures.split(","))
    for seq in itertools.count(1):
        if args.count and seq > args.count:
            break
        gesture = next(gestures)
        payload = protocol.encode(
            "fake-detector", run=run, seq=seq, gesture=gesture, hand="Right", score=1.0,
            mono_ns=time.monotonic_ns(),
        )
        service.publish(protocol.GESTURE, payload, protocol.QOS_EVENT).wait_for_publish(5)
        log.info("published %s (seq %d)", gesture, seq)
        if stop.wait(args.interval):
            break
    service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
