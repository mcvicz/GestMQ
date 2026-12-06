"""Laboratorium GestMQ: program waszej grupy.

Uruchomienie:   python main.py          (Windows: dwuklik w uruchom.bat)
Test offline:   python main.py --test   (Windows: test.bat), bez sieci i kamery
Zatrzymanie:    Ctrl+C

Instrukcja krok po kroku, z podpowiedziami na końcu: instrukcja.pdf
Skrót, rysunek dłoni i rozwiązywanie problemów: CZYTAJ.txt, dlon.png

Po każdej zmianie zapiszcie plik (Ctrl+S) i uruchomcie program jeszcze raz.
Wcięcia: 4 spacje na każdy poziom, bez klawisza Tab.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # biblioteki z tego folderu
from gestlab import Lab  # noqa: E402

# ---------------------------------------------------------------------------
# ZADANIE 1: połączenie.
# GROUP i SERVER są już wpisane; sprawdźcie, czy zgadzają się z projektorem.
# Zmieńcie TEXT, EMOJI i COLOR (tylko to, co w cudzysłowie), zapiszcie plik
# i uruchomcie program. Kafelek waszej grupy na projektorze zmieni się na
# "online" i pokaże wasz napis.
# ---------------------------------------------------------------------------
GROUP = "g1"  # wasza grupa: g1, g2, g3 albo g4
SERVER = "10.42.0.1"  # adres serwera z projektora
TEXT = "Cześć!"  # co pokaże wasz kafelek, gdy serwer potwierdzi gest
EMOJI = "👋"
COLOR = "#e5484d"  # kolor napisu na kafelku, np. "#30a46c" albo "orange"

lab = Lab(GROUP, SERVER, text=TEXT, emoji=EMOJI, color=COLOR)


# ---------------------------------------------------------------------------
# ZADANIE 2: gotowy gest z MediaPipe.
# Program wywołuje tę funkcję dla każdej klatki z kamery i podaje jej dłoń
# (hand). Funkcja ma zwrócić True, gdy widać WASZ gest, a w innym razie False.
# Nazwę gestu macie na projektorze i w konsoli ("Wasze zadania: ...").
#   hand.gesture   gest rozpoznany przez MediaPipe, np. "Victory" albo "None"
#   hand.score     pewność rozpoznania, od 0 do 1
# Sprawdzenie: test.bat, kolumna "zad.2 TAK" (20/20 tylko przy waszym geście).
# ---------------------------------------------------------------------------
@lab.task2
def nasz_gest(hand):
    return False  # TODO


# ---------------------------------------------------------------------------
# ZADANIE 3: własne rozpoznawanie z punktów dłoni.
# Funkcja zwraca, ile palców jest wyprostowanych (od 0 do 5). Gdy wyjdzie
# wasza liczba (z projektora), program sam wyśle zgłoszenie, a serwer sprawdzi
# je swoim liczeniem. Sprawdzenie: test.bat, w kolumnie "zad.3" wszędzie OK.
#
# Dłoń to 21 punktów (rysunek: dlon.png). Nadgarstek to punkt 0.
#   hand.joints("index")  -> (5, 6, 7, 8): nasada MCP, staw PIP, staw DIP, czubek TIP
#   hand.distance(a, b)   -> odległość punktów a i b w pikselach
#   hand.point(i)         -> (x, y) punktu i w pikselach, y rośnie w dół
#   hand.palm_size()      -> wielkość dłoni, przydatna do progów
# Palce: "thumb", "index", "middle", "ring", "pinky".
#
# Podpowiedź: wyprostowany palec ma czubek dalej od nadgarstka niż staw PIP.
# Kciuk zgina się w inną stronę; zostawcie go na koniec.
# Więcej podpowiedzi: instrukcja.pdf, rozdział "Podpowiedzi".
# ---------------------------------------------------------------------------
@lab.task3
def ile_palcow(hand):
    licznik = 0
    for palec in ("index", "middle", "ring", "pinky"):
        mcp, pip, dip, tip = hand.joints(palec)  # numery punktów tego palca
        # TODO: jeśli palec jest wyprostowany, dodajcie 1 do licznika
    # TODO na koniec: kciuk, hand.joints("thumb") == (1, 2, 3, 4)
    return licznik


lab.run()
