"""The documents must say what the system does: gestures, messages, the lecture text."""

import json
import re
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
LAB = json.loads((ROOT / "deploy" / "lab.json").read_text(encoding="utf-8"))
SCRIPT = runpy.run_path(str(DOCS / "wyklad" / "scenariusz.py"))
PAGES = [ROOT / "README.md", *sorted(DOCS.glob("*.md"))]


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("group", LAB["groups"], ids=lambda g: g["id"])
def test_group_gestures(group):
    assert f'| {group["id"]} | `"{group["builtin"]}"` |' in text(DOCS / "07-prowadzenie-labu.md")
    assert f'{group["id"]} `{group["builtin"]}` i {group["fingers"]}' in text(DOCS / "04-plan-przeprowadzenia-zajec.md")


def test_handout_gestures():
    row = re.search(r"Wasz gest.*?</tr>", text(DOCS / "lab" / "instrukcja.html"), re.S)[0]
    assert re.findall(r"<code>(\w+)</code>", row) == [g["builtin"] for g in LAB["groups"]]


def test_slide_notes_are_the_script():
    for name, who, said in SCRIPT["S"]:
        note = re.search(r"<aside>(.*?)</aside>", text(DOCS / "wyklad" / "project" / "slides" / f"{name}.html"), re.S)[1]
        assert note == f"{who}: {said}", name


def test_printed_script_is_current():
    assert text(DOCS / "09-scenariusz-wykladu.md") == SCRIPT["markdown"](DOCS / "wyklad" / "project"), "make scenariusz"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_links_lead_somewhere(page):
    for target in re.findall(r"\]\((?!https?:|#)([^)#]+)", text(page)):
        assert (page.parent / target).exists(), target


def test_protocol_examples_are_json():
    blocks = re.findall(r"```json\n(.*?)```", text(DOCS / "08-protokol.md"), re.S)
    assert len(blocks) >= 6
    for block in blocks:
        for message in re.split(r"\n(?=\{)", block.strip()):
            json.loads(message.replace("{…,", "{").replace("{…}", "{}").replace(", …", "").replace("\n", " "))


def test_no_points_left():
    """The lab has no points any more; the hand still has 21 of them."""
    for page in [*PAGES, DOCS / "lab" / "instrukcja.html", ROOT / "lab" / "kit" / "CZYTAJ.txt"]:
        assert not re.search(r"\bpkt\b|dolicza punkty|liczy punkty|punkty grup", text(page), re.I), page.name
