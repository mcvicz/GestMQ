"""deploy/pi5-fan.sh: changes config.txt once, only on a Pi 5."""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "pi5-fan.sh"


def run(tmp_path, model: str) -> str:
    (tmp_path / "model").write_bytes(model.encode() + b"\0")
    return subprocess.run(["bash", str(SCRIPT), str(tmp_path / "config.txt")], check=True, text=True,
                          capture_output=True, env=dict(os.environ, GESTMQ_MODEL_FILE=str(tmp_path / "model"))).stdout


def test_fan_lines_are_added_once_on_a_pi_5(tmp_path):
    config = tmp_path / "config.txt"
    config.write_text("[pi5]\ndtoverlay=nospi10\n")
    assert "after a reboot" in run(tmp_path, "Raspberry Pi 5 Model B Rev 1.0")
    first = config.read_text()
    assert first.startswith("[pi5]\ndtoverlay=nospi10\n") and first.count("dtparam=cooling_fan=on") == 1
    # the lines must not end up in the [pi5] section above
    assert first.index("[all]") < first.index("dtparam=cooling_fan=on")
    assert (tmp_path / "config.txt.bak-gestmq").read_text() == "[pi5]\ndtoverlay=nospi10\n"
    assert "already set" in run(tmp_path, "Raspberry Pi 5 Model B Rev 1.0")
    assert config.read_text() == first


def test_other_boards_are_left_alone(tmp_path):
    (tmp_path / "config.txt").write_text("[all]\n")
    assert "skipped" in run(tmp_path, "Raspberry Pi 4 Model B Rev 1.2")
    assert (tmp_path / "config.txt").read_text() == "[all]\n"
