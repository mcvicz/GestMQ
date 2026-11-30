"""Device side of the command protocol, shared by the laptop and LED clients.

A device subscribes to ``gestmq/<name>/cmd``, runs each command once and
answers on the command's MQTT 5 Response Topic (default ``gestmq/<name>/ack``)
with the same Correlation Data. A command delivered twice (QoS 1) is
acknowledged again without running it again.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from .. import protocol
from ..config import BrokerSettings
from ..mqttio import Service, publish_properties

log = logging.getLogger("gestmq.device")

# execute(command message) -> (ok, error text or None)
Executor = Callable[[dict[str, Any]], tuple[bool, str | None]]


def serve(
    name: str,
    broker: BrokerSettings,
    execute: Executor,
    stop: threading.Event,
    *,
    session_expiry_s: int = 0,
) -> None:
    """Run the device until ``stop`` is set."""
    done = protocol.Recent()  # cmd id -> (ok, error)

    def on_cmd(client, userdata, message) -> None:
        msg = protocol.decode(message.payload)
        if msg is None:
            return
        cmd_id = msg.get("id")
        if cmd_id in done:
            ok, error = done.get(cmd_id)
            log.info("duplicate command %s, acknowledging again", cmd_id)
        else:
            try:
                ok, error = execute(msg)
            except Exception as exc:  # a broken device must still answer
                log.exception("command %s failed", cmd_id)
                ok, error = False, str(exc)
            done.put(cmd_id, (ok, error))
            log.info("%s %s -> ok=%s", cmd_id, msg.get("action"), ok)

        response_topic = getattr(message.properties, "ResponseTopic", None) or protocol.ack_topic(name)
        correlation = getattr(message.properties, "CorrelationData", None)
        properties = publish_properties(CorrelationData=correlation) if correlation else None
        fields: dict[str, Any] = {"id": cmd_id, "ok": ok}
        if error:
            fields["error"] = error
        service.publish(response_topic, protocol.encode(name, **fields), protocol.QOS_EVENT,
                        properties=properties)

    service = Service(name, broker, session_expiry_s=session_expiry_s)
    service.subscribe(protocol.cmd_topic(name), protocol.QOS_EVENT, on_cmd)
    service.start()
    log.info("%s waiting for commands from %s:%s", name, broker.host, broker.port)
    stop.wait()
    service.stop()
