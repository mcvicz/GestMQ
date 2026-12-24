"""GestMQ: program waszej grupy.

Piszecie TYLKO między liniami "TODO: POCZĄTEK" i "TODO: KONIEC".
Trzy kreski ___ to puste miejsce: skasujcie je i wpiszcie swoje.

Po każdej zmianie:
  1. Ctrl+S            zapis pliku
  2. test.bat          sprawdza wasz kod bez kamery i pisze, co poprawić
  3. uruchom.bat       łączy się z serwerem (zatrzymanie: Ctrl+C)

Krok po kroku: instrukcja.pdf. Rysunek dłoni z numerami punktów: dlon.png.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # biblioteki z tego folderu
from gestlab import Lab  # noqa: E402

GROUP = "g1"  # numer waszej grupy, wpisał go serwer
SERVER = "10.42.0.1"  # adres serwera, jest też na projektorze

# ================= TODO 0 (podpis): POCZĄTEK =================
# Zmieńcie tekst w cudzysłowach. Zobaczycie go na projektorze.
TEXT = "Cześć!"
EMOJI = "👋"
COLOR = "orange"  # kolor po angielsku, np. "red", "lime", "violet"
# ================= TODO 0: KONIEC ============================

lab = Lab(GROUP, SERVER, text=TEXT, emoji=EMOJI, color=COLOR)


# -------------------------------------------------------------
# ZADANIE 1: zapalcie swoje diody przez MQTT.
# Program wywołuje tę funkcję raz, zaraz po połączeniu.
# -------------------------------------------------------------
@lab.task1
def zapal_diody():
    # ================= TODO 1: POCZĄTEK =================
    # Pierwsze ___ : topic, na którym diody czekają na polecenia: gestmq/led/cmd
    # Drugie ___   : polecenie, po angielsku "mrugnij": blink
    lab.publish("___", {"action": "___", "led": lab.led})
    # ================= TODO 1: KONIEC ===================


# -------------------------------------------------------------
# ZADANIE 2: gest, który rozpoznaje MediaPipe.
# Program wywołuje tę funkcję dla każdej klatki z kamery.
# hand.gesture to nazwa gestu z tej klatki, np. "Thumb_Up".
# -------------------------------------------------------------
@lab.task2
def nasz_gest(hand):
    # ================= TODO 2: POCZĄTEK =================
    # Wpiszcie nazwę waszego gestu, dokładnie tak jak na projektorze.
    return hand.gesture == "___"
    # ================= TODO 2: KONIEC ===================


# -------------------------------------------------------------
# ZADANIE 3: policzcie wyprostowane palce, bez kciuka.
# Pętla for sprawdza po kolei cztery palce. Każdy palec ma cztery
# punkty: mcp (nasada), pip (staw), dip (staw) i tip (czubek).
# hand.distance(0, tip) to odległość nadgarstka (punkt 0) od czubka.
# -------------------------------------------------------------
@lab.task3
def ile_palcow(hand):
    licznik = 0
    for palec in ("index", "middle", "ring", "pinky"):
        mcp, pip, dip, tip = hand.joints(palec)
        # ================= TODO 3: POCZĄTEK =================
        # Palec jest wyprostowany, gdy jego CZUBEK jest dalej od nadgarstka
        # niż jego STAW pip. Wtedy licznik rośnie o jeden.
        if hand.distance(0, ___) > hand.distance(0, ___):
            licznik = licznik + ___
        # ================= TODO 3: KONIEC ===================
    return licznik


# -------------------------------------------------------------
# ZADANIE 4: sejf. Kamera widzi PIN pokazywany palcami.
# Wasze liczenie z zadania 3 zamienia palce na cyfry. Program
# wywołuje tę funkcję po każdej nowej cyfrze i podaje listę cyfr:
# najpierw [3], potem [3, 1], potem [3, 1, 4], potem [3, 1, 4, 2].
# Ten sam kod startuje w finale, czyli w wyścigu grup.
# -------------------------------------------------------------
@lab.task4
def sejf(cyfry):
    # ================= TODO 4: POCZĄTEK =================
    # Pierwsze ___ : ile cyfr ma PIN?
    # Drugie ___   : numer waszej grupy, np. g7
    # Trzecie ___  : co wysyłacie? (nazwa listy)
    # Czwarte ___  : QoS. PIN nie może zginąć po drodze: 0 czy 1?
    if len(cyfry) == ___:
        lab.publish("gestmq/___/pin", {"pin": ___}, qos=___)
    # ================= TODO 4: KONIEC ===================


# -------------------------------------------------------------
# BONUS dla szybkich: czy kciuk jest wystawiony?
# Kciuk zgina się w poprzek dłoni, więc mierzcie od nasady małego
# palca (punkt 17), a nie od nadgarstka. Czubek kciuka to punkt 4,
# jego staw to punkt 3. Wzór macie w zadaniu 3.
# -------------------------------------------------------------
@lab.bonus
def kciuk(hand):
    # ================= TODO BONUS: POCZĄTEK =================
    return False
    # ================= TODO BONUS: KONIEC ===================


lab.run()
