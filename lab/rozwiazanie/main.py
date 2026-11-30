"""Rozwiązanie wzorcowe dla prowadzących (NIE trafia do zestawu dla studentów).

Działa dla każdej grupy: zadanie 2 sprawdza gest grupy z serwera, zadanie 3
liczy palce tak samo jak serwer (gestmq/reference.py). Grupa i serwer z
argumentów albo zmiennych środowiskowych, żeby dało się puścić 4 kopie naraz:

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


@lab.task2
def nasz_gest(hand):
    target = lab.target or lab._offline_target() or {}
    return hand.gesture == target.get("builtin")


@lab.task3
def ile_palcow(hand):
    licznik = 0
    for palec in ("index", "middle", "ring", "pinky"):
        mcp, pip, dip, tip = hand.joints(palec)
        if hand.distance(0, tip) > hand.distance(0, pip):
            licznik += 1
    # kciuk: zgięty kieruje czubek w stronę małego palca (punkt 17)
    cmc, mcp, ip, tip = hand.joints("thumb")
    if hand.distance(tip, 17) > hand.distance(ip, 17):
        licznik += 1
    return licznik


lab.run()
