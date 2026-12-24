"""Kit downloads: the server address and the group are filled in per request."""

import http.client
import io
import json
import threading
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from gestmq.lab import LabConfig
from gestmq.tools import build_kit
from gestmq.web import make_handler

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    kit = tmp_path_factory.mktemp("kit")
    build_kit.main([str(kit)])
    config = LabConfig.from_dict(json.loads((ROOT / "deploy" / "lab.json").read_text()))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ROOT / "dashboard", kit, config))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()


def get(port, path, host="192.168.0.23:8080"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path, headers={"Host": host})
    response = conn.getresponse()
    return response.status, response.read()


def test_group_kit_has_server_and_group_filled_in(server):
    status, body = get(server, "/kit/g3/gestlab.zip")
    assert status == 200
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        main = z.read("gestlab/main.py").decode()
        assert 'GROUP = "g3"' in main and 'SERVER = "192.168.0.23"' in main
        assert 'SERVER = "192.168.0.23"' in z.read("gestlab/przyklad.py").decode()
        names = z.namelist()
        assert names.count("gestlab/main.py") == 1
        assert "gestlab/paho/mqtt/client.py" in names and "gestlab/hand.py" in names


def test_page_lists_groups_with_powershell_line(server):
    status, body = get(server, "/kit/")
    page = body.decode()
    assert status == 200 and "Serwer: <b>192.168.0.23</b>" in page
    assert "iwr http://192.168.0.23:8080/kit/g4/gestlab.zip" in page


def test_presenter_has_a_kit_but_no_card(server):
    status, body = get(server, "/kit/g0/gestlab.zip")
    assert status == 200
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        assert 'GROUP = "g0"' in z.read("gestlab/main.py").decode()
    page = get(server, "/kit/")[1].decode()
    assert page.count('<section class="card"') == 4 and 'href="/kit/g0/gestlab.zip"' in page


def test_unknown_group_and_hostile_host(server):
    assert get(server, "/kit/g9/gestlab.zip")[0] == 404
    status, body = get(server, "/kit/g1/gestlab.zip", host='x";import os;"')
    assert status == 200
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        server_line = next(line for line in z.read("gestlab/main.py").decode().splitlines()
                           if line.startswith("SERVER = "))
        assert "import" not in server_line and '";' not in server_line


def test_static_dashboard(server):
    assert get(server, "/lab.html")[0] == 200
