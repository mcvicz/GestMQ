"""Records hand frames from the live stream into a sample for the student kit.

    python -m gestmq.tools.record NAME [--host gestmq.local] [--frames 20]

Hold the gesture in front of the camera. Frames with a hand are saved to
lab/kit/probki/NAME.jsonl, labelled with MediaPipe's gesture and the reference
finger count, so the offline test (main.py --test) and the dashboard replay
use real hands from the real camera.
"""

from __future__ import annotations

import argparse
import json
import threading
from collections import Counter
from pathlib import Path

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .. import protocol, reference
from ..hand import Hand

SAMPLES = Path(__file__).resolve().parents[2] / "lab" / "kit" / "probki"
SKIP = 5  # first frames while the hand settles
KEEP = ("w", "h", "hand", "gesture", "score", "lm")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", help="file name without .jsonl, e.g. 3_palce or Victory")
    parser.add_argument("--host", default="gestmq.local")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--frames", type=int, default=20)
    args = parser.parse_args(argv)

    frames: list[dict] = []
    seen = 0
    done = threading.Event()

    def on_message(client, userdata, message):
        nonlocal seen
        msg = protocol.decode(message.payload)
        hand = Hand.from_message(msg) if msg else None
        if hand is None or done.is_set():
            return
        seen += 1
        if seen <= SKIP:
            return
        frame = {k: msg.get(k) for k in KEEP}
        frame["label"] = {"gesture": hand.gesture, "count": reference.count(hand),
                          "thumb": reference.is_up(hand, "thumb")}
        frames.append(frame)
        print(f"\r{len(frames)}/{args.frames}  {hand.gesture:12}  {reference.count(hand)} fingers", end="")
        if len(frames) >= args.frames:
            done.set()

    client = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    client.on_message = on_message
    client.on_connect = lambda c, u, f, rc, p: c.subscribe(protocol.HAND, 0)
    client.connect(args.host, args.port, keepalive=10)
    client.loop_start()
    print(f"show '{args.name}' to the camera...")
    try:
        done.wait()
    except KeyboardInterrupt:
        print("\ninterrupted, nothing saved")
        return 1
    finally:
        client.loop_stop()
    print()
    out = SAMPLES / f"{args.name}.jsonl"
    out.write_text("".join(json.dumps(f, separators=(",", ":")) + "\n" for f in frames), encoding="utf-8")
    gestures = Counter(f["label"]["gesture"] for f in frames)
    counts = Counter(f["label"]["count"] for f in frames)
    print(f"saved {out}: gestures {dict(gestures)}, finger counts {dict(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
