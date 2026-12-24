"""Rozwiązanie wzorcowe dla prowadzących (NIE trafia do zestawu dla studentów).

Funkcje są takie jak w lab/kit/main.py po uzupełnieniu pustych miejsc; gest
i topic biorą numer grupy z argumentu, żeby dało się puścić 4 kopie naraz:

    python main.py g3 10.42.0.1
    python main.py --test          (grupa z GESTMQ_GROUP, domyślnie g1)
"""

import os
import sys

KIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit")
sys.path.insert(0, os.environ.get("GESTMQ_KIT", KIT))
from gestlab import Lab  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
GROUP = args[0] if args else os.environ.get("GESTMQ_GROUP", "g1")
SERVER = args[1] if len(args) > 1 else os.environ.get("GESTMQ_SERVER", "localhost")
PORT = int(os.environ.get("GESTMQ_PORT", "1883"))

lab = Lab(GROUP, SERVER, port=PORT, text="Rozwiązanie " + GROUP, emoji="✅", color="#30a46c")


@lab.task1
def zapal_diody():
    lab.publish("gestmq/led/cmd", {"action": "blink", "led": lab.led})


@lab.task2
def nasz_gest(hand):
    return hand.gesture == lab.target["builtin"]  # u grup: nazwa gestu w cudzysłowie


@lab.task3
def ile_palcow(hand):
    licznik = 0
    for palec in ("index", "middle", "ring", "pinky"):
        mcp, pip, dip, tip = hand.joints(palec)
        if hand.distance(0, tip) > hand.distance(0, pip):
            licznik = licznik + 1
    return licznik


@lab.task4
def sejf(cyfry):
    if len(cyfry) == 4:
        lab.publish("gestmq/" + GROUP + "/pin", {"pin": cyfry}, qos=1)


@lab.bonus
def kciuk(hand):
    return hand.distance(4, 17) > hand.distance(3, 17)


lab.run()
