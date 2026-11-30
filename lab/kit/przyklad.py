"""Przykład z rozwiązaniem: rozpoznawanie szczypania z punktów dłoni.

Szczypanie: czubek kciuka (punkt 4) dotyka czubka palca wskazującego (punkt 8).
Program tylko odbiera punkty dłoni i wypisuje, co z nich policzył. Niczego
nie wysyła do serwera i nie zdobywa punktów.

Uruchomienie:  python przyklad.py      (Windows: przyklad.bat)
Bez serwera albo z --test pokazuje nagrane dłonie z folderu probki/.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # biblioteki z tego folderu
from gestlab import watch  # noqa: E402

SERVER = "10.42.0.1"  # adres serwera z projektora
PROG = 0.3  # krótsza odległość (w wielkościach dłoni) = palce się stykają


def szczypanie(hand):
    """True, gdy kciuk dotyka palca wskazującego."""
    odleglosc = hand.distance(4, 8)  # czubek kciuka do czubka wskazującego, w pikselach
    wzgledna = odleglosc / hand.palm_size()  # ta sama odległość w wielkościach dłoni
    return wzgledna < PROG


def kazda_klatka(hand):
    """Wywoływana dla kolejnych klatek z kamery."""
    if hand is None:
        print("brak dłoni w kadrze")
        return
    wzgledna = hand.distance(4, 8) / hand.palm_size()
    napis = "SZCZYPANIE" if szczypanie(hand) else ""
    print("klatka %s: kciuk-wskazujący %.2f dłoni  %s" % (hand.frame, wzgledna, napis))


watch(SERVER, kazda_klatka)
