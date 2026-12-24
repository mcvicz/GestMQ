"""sprawdz.py (the lab PC check) and the report collector."""

from __future__ import annotations

import importlib.util
import json
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

from gestmq.tools import build_kit, preflight

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "lab" / "kit"
MOSQUITTO = shutil.which("mosquitto") or next(
    (p for p in ("/opt/homebrew/opt/mosquitto/sbin/mosquitto", "/usr/sbin/mosquitto") if Path(p).exists()), None)


def load_sprawdz():
    spec = importlib.util.spec_from_file_location("sprawdz", KIT / "sprawdz.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sprawdz():
    return load_sprawdz()


@pytest.fixture
def kit_dir(tmp_path):
    folder = tmp_path / "gestlab"
    for name, data in build_kit.kit_files(ROOT / "deploy" / "lab.json"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return folder


def test_reads_server_and_group_from_main(sprawdz, kit_dir):
    text = (kit_dir / "main.py").read_text(encoding="utf-8")
    (kit_dir / "main.py").write_text(text.replace('GROUP = "g1"', 'GROUP = "g3"'), encoding="utf-8")
    assert sprawdz.read_main(str(kit_dir / "main.py")) == ("10.42.0.1", "g3")
    assert sprawdz.read_main(str(kit_dir / "nie-ma.py")) == (None, None)


def test_folder_check_catches_an_unpacked_zip_and_missing_files(sprawdz, kit_dir, tmp_path):
    assert sprawdz.check_folder(str(kit_dir))[0] == sprawdz.OK
    inside_zip = tmp_path / "Temp1_gestlab-windows.zip" / "gestlab"
    shutil.copytree(kit_dir, inside_zip)
    status, _, details = sprawdz.check_folder(str(inside_zip))
    assert status == sprawdz.FAIL and "Wyodrębnij wszystkie" in details
    (kit_dir / "hand.py").unlink()
    status, _, details = sprawdz.check_folder(str(kit_dir))
    assert status == sprawdz.FAIL and "hand.py" in details


def test_unreachable_broker_is_an_error_with_a_hint(sprawdz):
    with socket.socket() as s:  # a port nobody listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    status, what, details = sprawdz.check_port("127.0.0.1", port, "broker MQTT", sprawdz.FAIL, timeout=1)
    assert status == sprawdz.FAIL and "SERVER w main.py" in details


def test_summary_line_counts_errors_and_warnings(sprawdz):
    text = sprawdz.render([("OK", "a", "x"), ("UWAGA", "b", "y"), ("BŁĄD", "c", "z")], "10.0.0.1", "g2")
    assert "WYNIK: błędy: 1, uwagi: 1." in text
    assert "WYNIK: wszystko gotowe." in sprawdz.render([("OK", "a", "x")], "10.0.0.1", "g2")


def test_kit_ships_the_check_with_windows_line_ends(kit_dir):
    assert (kit_dir / "sprawdz.py").is_file()
    bat = (kit_dir / "sprawdz.bat").read_bytes()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")
    for launcher in ("sprawdz.bat", "uruchom.bat"):
        assert b'findstr /i /l /c:".zip"' in (kit_dir / launcher).read_bytes()


def test_collector_shows_only_what_is_not_ok():
    reports = {"LAB-PC1": {"group": "g1", "server": "10.0.0.5", "ts": 0, "results": [["OK", "system", "x"]]},
               "LAB-PC2": {"group": "g2", "server": "10.0.0.5", "ts": 0,
                           "results": [["OK", "system", "x"], ["BŁĄD", "port 1883", "timed out"]]}}
    text = preflight.render(reports)
    assert "LAB-PC1" in text and "READY" in text
    assert "BROKEN" in text and "[BŁĄD] port 1883: timed out" in text
    assert "system" not in text.split("LAB-PC2")[1]


@pytest.mark.skipif(MOSQUITTO is None, reason="mosquitto not installed")
def test_report_reaches_the_broker_and_the_collector(sprawdz, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    conf = tmp_path / "m.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n")
    broker = subprocess.Popen([MOSQUITTO, "-c", str(conf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        report = {"v": 1, "host": "LAB-PC9", "group": "g4", "server": "127.0.0.1", "ts": 0,
                  "results": [["OK", "system", "x"]]}
        results, sent = sprawdz.check_mqtt("127.0.0.1", report, listen_s=0.5, port=port)
        assert sent, results
        assert any(r[1] == "serwer laba" and r[0] == sprawdz.WARN for r in results)  # no lab server running
        stored = preflight.collect("127.0.0.1", port, wait_s=1.0)
        assert stored["LAB-PC9"]["group"] == "g4"
        assert json.dumps(stored["LAB-PC9"]["results"]).count("broker MQTT") == 1
    finally:
        broker.terminate()
        broker.wait(5)


def run_start(kit_dir, source, *args):
    (kit_dir / "case.py").write_text(source, encoding="utf-8")
    return subprocess.run(["python3", str(kit_dir / "start.py"), "case.py", *args],
                          capture_output=True, text=True, timeout=60)


def test_start_explains_syntax_errors_in_polish(kit_dir):
    main = (kit_dir / "main.py").read_text(encoding="utf-8")
    no_colon = run_start(kit_dir, main.replace("def nasz_gest(hand):", "def nasz_gest(hand)", 1))
    line = main.splitlines().index("def nasz_gest(hand):") + 1
    assert no_colon.returncode == 1 and f"linia {line}" in no_colon.stdout and "dwukropka" in no_colon.stdout
    body = '    return hand.gesture == "___"'
    assert body in main
    mixed = run_start(kit_dir, main.replace(body, "\treturn False\n    pass", 1))
    assert mixed.returncode == 1 and "BŁĄD w pliku case.py" in mixed.stdout and "4 spacje" in mixed.stdout


def test_start_runs_a_correct_program_with_its_arguments(kit_dir):
    done = run_start(kit_dir, "import sys\nprint('ARGS', sys.argv[1:], __name__)\n", "--test")
    assert done.returncode == 0 and "ARGS ['--test'] __main__" in done.stdout


def test_launcher_goes_through_start(kit_dir):
    assert b"%PY% start.py main.py %*" in (kit_dir / "uruchom.bat").read_bytes()
