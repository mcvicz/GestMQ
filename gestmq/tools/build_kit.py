"""Builds the student kit zips that the dashboard serves (http://<pi>:8080/kit/).

    python -m gestmq.tools.build_kit OUT_DIR [--python-embed FILE] [--lab-config FILE]

gestlab.zip          lab/kit + gestmq/hand.py + paho-mqtt (pure Python, copied
                     from this environment with its licenses) + zadania.json
                     (the groups' tasks, for the offline test)
gestlab-windows.zip  the same plus an embeddable Python in python/, for lab
                     PCs without Python: unzip and double-click uruchom.bat,
                     no installer, no admin rights
base/*.zip           the same zips without the files that name the server and
                     the group (TEMPLATED); gestmq.web appends those, filled
                     in, to each download

The kit needs only Python 3.9+ and no network access besides the broker.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import zipfile
from pathlib import Path

import paho.mqtt

from ..lab import LabConfig

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / "lab" / "kit"
TOP = "gestlab"  # folder inside the zip
CRLF = {".bat", ".txt"}  # Windows Notepad and cmd.exe prefer CRLF
TEMPLATED = ("main.py", "przyklad.py", "podglad.py")  # carry SERVER (and GROUP)
DEFAULT_SERVER = "10.42.0.1"
DEFAULT_GROUP = "g1"
ZIPS = ("gestlab.zip", "gestlab-windows.zip")


def personalize(name: str, data: bytes, server: str | None = None, group: str | None = None) -> bytes:
    """A templated kit file with the server address (and, in main.py, the group) filled in."""
    text = data.decode("utf-8")
    if server:
        text = text.replace(f'SERVER = "{DEFAULT_SERVER}"', f'SERVER = "{server}"', 1)
    if group and name == "main.py":
        text = text.replace(f'GROUP = "{DEFAULT_GROUP}"', f'GROUP = "{group}"', 1)
    return text.encode("utf-8")


def kit_files(lab_config: Path) -> list[tuple[str, bytes]]:
    files = []
    for path in sorted(KIT.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts or path.name.startswith("."):
            continue
        data = path.read_bytes()
        if path.suffix in CRLF:
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        files.append((path.relative_to(KIT).as_posix(), data))
    files.append(("hand.py", (ROOT / "gestmq" / "hand.py").read_bytes()))

    paho_dir = Path(paho.mqtt.__file__).resolve().parent.parent
    for path in sorted(paho_dir.rglob("*.py")) + sorted(paho_dir.rglob("py.typed")):
        if "__pycache__" not in path.parts:
            files.append(("paho/" + path.relative_to(paho_dir).as_posix(), path.read_bytes()))
    dist = importlib.metadata.distribution("paho-mqtt")
    for f in dist.files or []:
        if "licens" in str(f).lower():
            files.append((f"paho/{Path(str(f)).name}", Path(dist.locate_file(f)).read_bytes()))

    config = json.loads(lab_config.read_text(encoding="utf-8"))
    lab = LabConfig.from_dict(config)
    tasks = {"groups": [{k: v for k, v in g.public().items() if k != "color"} for g in lab.everyone.values()]}
    files.append(("zadania.json", json.dumps(tasks, ensure_ascii=False, indent=2).encode()))
    return files


def write_zip(path: Path, files: list[tuple[str, bytes]], embed: Path | None = None) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in files:
            out.writestr(f"{TOP}/{name}", data)
        if embed is not None:
            with zipfile.ZipFile(embed) as python:
                for info in python.infolist():
                    if not info.is_dir():
                        out.writestr(f"{TOP}/python/{info.filename}", python.read(info))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--python-embed", type=Path, help="python-3.x-embed-amd64.zip from python.org")
    parser.add_argument("--lab-config", type=Path, default=ROOT / "deploy" / "lab.json")
    args = parser.parse_args(argv)

    (args.out / "base").mkdir(parents=True, exist_ok=True)
    files = kit_files(args.lab_config)
    base = [(name, data) for name, data in files if name not in TEMPLATED]
    embed = args.python_embed if args.python_embed and args.python_embed.is_file() else None
    built = []
    for zip_name, python in (("gestlab.zip", None), ("gestlab-windows.zip", embed)):
        if zip_name.endswith("-windows.zip") and python is None:
            continue
        write_zip(args.out / zip_name, files, python)
        write_zip(args.out / "base" / zip_name, base, python)
        built.append(zip_name)
    manual = KIT / "instrukcja.pdf"
    if manual.is_file():
        (args.out / "instrukcja.pdf").write_bytes(manual.read_bytes())
    for name in built:
        print(f"{args.out / name}: {(args.out / name).stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
