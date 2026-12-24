"""Podgląd ruchu MQTT: wypisuje wszystko, co przechodzi przez broker.

To jest cały klient MQTT w kilkunastu linijkach, bez biblioteki gestlab. Tu
niczego nie zmieniacie: podglad.bat sam pyta o topic. Spróbujcie
"gestmq/+/result" albo "gestmq/lab/#" i zobaczcie, jak działają znaki + i #.

    python podglad.py 10.42.0.1 "gestmq/+/result"
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paho.mqtt.client as mqtt  # noqa: E402
from paho.mqtt.enums import CallbackAPIVersion  # noqa: E402

SERVER = "10.42.0.1"  # adres serwera; można też podać go jako argument
if len(sys.argv) > 1 and sys.argv[1] != "-":
    SERVER = sys.argv[1]
TOPIC = sys.argv[2] if len(sys.argv) > 2 else "gestmq/#"  # wszystko poza strumieniem dłoni
SKIP_HAND = True  # strumień dłoni to ok. 15 wiadomości na sekundę


def on_connect(client, userdata, flags, reason_code, properties):
    print("połączono, subskrybuję", TOPIC)
    client.subscribe(TOPIC, qos=1)


def on_message(client, userdata, message):
    if SKIP_HAND and message.topic == "gestmq/detector/hand":
        return
    flags = "QoS %d%s" % (message.qos, ", retained" if message.retain else "")
    print("%-28s [%s] %s" % (message.topic, flags, message.payload.decode(errors="replace")[:200]))


client = mqtt.Client(CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
client.on_connect = on_connect
client.on_message = on_message
client.connect(SERVER, 1883, keepalive=10)
try:
    client.loop_forever()
except KeyboardInterrupt:
    client.disconnect()
