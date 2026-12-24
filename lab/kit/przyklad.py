"""Przykład do zadania 3: czy palec wskazujący jest wyprostowany?

Tu niczego nie zmieniacie. Uruchomcie przyklad.bat i patrzcie na liczby, gdy
ktoś przed kamerą prostuje i zgina palec wskazujący. Program tylko odbiera
punkty dłoni i liczy; niczego nie wysyła i nie zdobywa punktów.

Bez serwera (albo przyklad_test.bat) pokazuje nagrane dłonie z folderu probki/.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # biblioteki z tego folderu
from gestlab import watch  # noqa: E402

SERVER = "10.42.0.1"  # adres serwera z projektora


def kazda_klatka(hand):
    """Wywoływana dla kolejnych klatek z kamery."""
    if hand is None:
        print("brak dłoni w kadrze")
        return
    czubek = hand.distance(0, 8)  # od nadgarstka (0) do czubka palca wskazującego (8)
    staw = hand.distance(0, 6)  # od nadgarstka (0) do jego stawu pip (6)
    if czubek > staw:
        wynik = "WYPROSTOWANY"
    else:
        wynik = "zgięty"
    print("czubek %4.0f   staw %4.0f   palec %s" % (czubek, staw, wynik))


watch(SERVER, kazda_klatka)
