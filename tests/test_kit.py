"""The students' main.py: the filled-in template passes its own test, and typical mistakes get a useful hint."""

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from gestmq.tools import build_kit

GESTURES = {"g1": "Thumb_Up", "g2": "Thumb_Down", "g3": "Victory", "g4": "Pointing_Up", "g0": "Open_Palm"}
LED = 'lab.publish("___", {"action": "___", "led": lab.led})'
GESTURE = 'hand.gesture == "___"'
IF = "if hand.distance(0, ___) > hand.distance(0, ___):"
COUNT = "licznik = licznik + ___"
SAFE_IF = "if len(cyfry) == ___:"
SAFE = 'lab.publish("gestmq/___/pin", {"pin": ___}, qos=___)'


def answers(group: str) -> dict[str, str]:
    """What the students type, keyed by the template line."""
    return {
        LED: 'lab.publish("gestmq/led/cmd", {"action": "blink", "led": lab.led})',
        GESTURE: f'hand.gesture == "{GESTURES[group]}"',
        IF: "if hand.distance(0, tip) > hand.distance(0, pip):",
        COUNT: "licznik = licznik + 1",
        SAFE_IF: "if len(cyfry) == 4:",
        SAFE: f'lab.publish("gestmq/{group}/pin", {{"pin": cyfry}}, qos=1)',
        "return False": "return hand.distance(4, 17) > hand.distance(3, 17)",
    }


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    out = tmp_path_factory.mktemp("kit")
    build_kit.main([str(out)])
    with zipfile.ZipFile(out / "gestlab.zip") as z:
        z.extractall(out)
    return out / "gestlab"


def offline_test(kit: Path, group: str = "g3", **changed: str) -> str:
    """Output of test.bat for main.py filled in for the group, with some answers changed (by constant name)."""
    text = (build_kit.KIT / "main.py").read_text(encoding="utf-8").replace('GROUP = "g1"', f'GROUP = "{group}"')
    lines = {**answers(group), **{globals()[name]: new for name, new in changed.items()}}
    for old, new in lines.items():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    # a file per call: the tests may run at the same time
    program = kit / f"main_{group}_{abs(hash(tuple(lines.items())))}.py"
    program.write_text(text, encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", str(kit / "start.py"), program.name, "--test"],
                          capture_output=True, text=True, encoding="utf-8")
    return done.stdout + done.stderr


@pytest.mark.parametrize("group", GESTURES)
def test_filled_in_template_is_right_for_every_group(kit, group):
    out = offline_test(kit, group)
    if group == "g0":  # no recording of an open palm called Open_Palm: only checked live
        assert out.count("DOBRZE") == 5
    else:
        assert out.count("DOBRZE") == 5 and "Wszystko działa" in out, out


def test_untouched_template_says_where_the_blanks_are(kit):
    out = subprocess.run([sys.executable, "-I", str(kit / "start.py"), "main.py", "--test"],
                         capture_output=True, text=True, encoding="utf-8").stdout
    source = (kit / "main.py").read_text(encoding="utf-8").splitlines()
    for line in (LED, GESTURE, IF, SAFE_IF):
        number = next(n for n, text in enumerate(source, start=1) if line in text)
        assert f"puste miejsce ___ w linii {number}" in out
    assert "DOBRZE\n" not in out.split("Poprawcie")[0]


@pytest.mark.parametrize("changed, hint", [
    ({"LED": 'lab.publish("gestmq/led", {"action": "blink", "led": lab.led})'}, "diody słuchają na 'gestmq/led/cmd'"),
    ({"LED": 'lab.publish("gestmq/led/cmd", {"action": "mrugnij", "led": lab.led})'}, "wpiszcie blink"),
    ({"GESTURE": 'hand.gesture == "victory"'}, "wielkie litery"),
    ({"GESTURE": "hand.gesture == Victory"}, 'dajcie go w cudzysłów: "Victory"'),
    ({"GESTURE": 'hand.gesture != "None"'}, "przy innym geście"),
    ({"IF": "if hand.distance(0, pip) > hand.distance(0, tip):"}, "ŹLE"),
    ({"COUNT": "licznik = licznik + 2"}, "zły wynik na"),
    ({"SAFE_IF": "if len(cyfry) == 3:"}, "za wcześnie"),
    ({"SAFE_IF": "if len(cyfry) == 5:"}, "sprawdźcie warunek if"),
    ({"SAFE": 'lab.publish("gestmq/3/pin", {"pin": cyfry}, qos=1)'}, "sejf słucha na 'gestmq/g3/pin'"),
    ({"SAFE": 'lab.publish("gestmq/g3/pin", {"pin": "cyfry"}, qos=1)'}, "wpiszcie nazwę listy: cyfry"),
    ({"SAFE": 'lab.publish("gestmq/g3/pin", {"pin": cyfry}, qos=0)'}, "ustawcie qos=1"),
    ({"IF": "if hand.distance(0, tip) > hand.distance(0, pip)"}, "brakuje dwukropka"),
])
def test_typical_mistakes_get_a_hint(kit, changed, hint):
    out = offline_test(kit, **changed)
    assert hint in out, out
    assert "Wszystko działa" not in out
