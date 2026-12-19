"""Sprawdzenie komputera przed zajęciami: Python, folder, sieć, broker MQTT.

Uruchomienie:   python sprawdz.py [ADRES_SERWERA]   (Windows: sprawdz.bat)

Adres serwera bierze z main.py (SERVER), chyba że podacie go jako argument.
Na końcu zapisuje raport do pliku raport-<komputer>.txt w tym folderze i,
jeśli broker odpowiada, wysyła go na serwer (topic gestmq/preflight/<komputer>),
żeby prowadzący widział wyniki wszystkich komputerów w jednym miejscu.
Niczego nie instaluje i niczego w systemie nie zmienia.
"""

from __future__ import annotations

import json
import os
import platform
import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from typing import List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # paho z tego folderu

OK, WARN, FAIL = "OK", "UWAGA", "BŁĄD"
PORTS = ((1883, "broker MQTT (programy grup)", FAIL), (8080, "strona z zestawem i dashboard", WARN),
         (9001, "MQTT przez WebSocket (dashboard)", WARN))

Result = Tuple[str, str, str]  # (status, what, details)


def read_main(path: str) -> Tuple[Optional[str], Optional[str]]:
    """SERVER and GROUP as written in main.py."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None, None
    server = re.search(r'^SERVER\s*=\s*"([^"]*)"', text, re.M)
    group = re.search(r'^GROUP\s*=\s*"([^"]*)"', text, re.M)
    return (server.group(1) if server else None), (group.group(1) if group else None)


def check_system() -> Result:
    machine = platform.machine()
    details = "%s, %s, Python %s (%s)" % (platform.platform(), machine, platform.python_version(),
                                          sys.executable)
    if os.name == "nt" and machine.upper() not in ("AMD64", "X86_64"):
        return WARN, "system", details + "; Python z zestawu jest dla 64-bitowego Windows (x64)"
    return OK, "system", details


def check_folder(here: str = HERE) -> Result:
    low = here.lower()
    if ".zip" in low:
        return FAIL, "folder", ("%s jest wewnątrz pliku zip. Rozpakujcie go: prawy przycisk na zipie, "
                                "\"Wyodrębnij wszystkie\", i uruchomcie z nowego folderu." % here)
    try:
        fd, probe = tempfile.mkstemp(prefix=".zapis-", dir=here)
        os.close(fd)
        os.remove(probe)
    except OSError as exc:
        return FAIL, "folder", "nie da się zapisywać w %s (%s); przenieście folder np. na Pulpit" % (here, exc)
    missing = [n for n in ("main.py", "gestlab.py", "hand.py", os.path.join("paho", "mqtt", "client.py"))
               if not os.path.exists(os.path.join(here, n))]
    if missing:
        return FAIL, "folder", "brakuje plików: %s; rozpakujcie zestaw jeszcze raz" % ", ".join(missing)
    note = ""
    if "onedrive" in low:
        note = "; folder jest w OneDrive (działa, ale bezpieczniej trzymać go poza nim)"
    return OK, "folder", here + note


def check_download_mark(here: str = HERE) -> Optional[Result]:
    """Windows marks files unpacked from a downloaded zip; it may then ask before running them."""
    if os.name != "nt":
        return None
    try:
        with open(os.path.join(here, "main.py") + ":Zone.Identifier", encoding="utf-8", errors="replace") as f:
            zone = f.read()
    except OSError:
        return OK, "oznaczenie \"z internetu\"", "brak, Windows nie będzie pytał przy uruchamianiu"
    zone_id = re.search(r"ZoneId=(\d)", zone)
    return WARN, "oznaczenie \"z internetu\"", (
        "pliki są oznaczone jako pobrane (ZoneId=%s); Windows może pytać o zgodę przy .bat. "
        "Da się to zdjąć przed rozpakowaniem: prawy przycisk na zipie, Właściwości, \"Odblokuj\"."
        % (zone_id.group(1) if zone_id else "?"))


def local_address(server: str) -> Optional[str]:
    """The address this PC uses towards the server (no packet is sent)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((server, 1883))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return None


def check_address(server: str) -> Result:
    mine = local_address(server)
    if mine is None:
        return FAIL, "adres komputera", "brak drogi do %s: komputer nie jest w żadnej sieci?" % server
    try:
        socket.inet_aton(server)
        same = mine.split(".")[:3] == server.split(".")[:3]
    except OSError:
        same = True  # a name, not an address: nothing to compare
    details = "%s (%s)" % (mine, socket.gethostname())
    if not same:
        return WARN, "adres komputera", details + "; inna podsieć niż serwer %s, ruch idzie przez router" % server
    return OK, "adres komputera", details


def check_port(server: str, port: int, what: str, severity: str, timeout: float = 3.0) -> Result:
    start = time.monotonic()
    try:
        with socket.create_connection((server, port), timeout=timeout):
            pass
    except OSError as exc:
        hint = "; sprawdźcie SERVER w main.py (adres z projektora)" if severity == FAIL else ""
        return severity, "port %d" % port, "%s: brak połączenia z %s:%d (%s)%s" % (what, server, port, exc, hint)
    return OK, "port %d" % port, "%s: %.0f ms" % (what, (time.monotonic() - start) * 1000)


def check_http(server: str) -> List[Result]:
    url = "http://%s:8080/kit/" % server
    out = []
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with direct.open(url, timeout=5) as r:
            out.append((OK, "strona zestawu", "%s: HTTP %d" % (url, r.status)))
    except Exception as exc:  # urllib raises many kinds
        out.append((WARN, "strona zestawu", "%s: %s" % (url, exc)))
    proxies = urllib.request.getproxies()
    proxy = proxies.get("http") or proxies.get("https")
    if proxy and not urllib.request.proxy_bypass(server):
        out.append((WARN, "proxy", "przeglądarka idzie przez proxy %s; jeśli strona %s się nie otwiera, "
                                   "trzeba dodać wyjątek dla %s (MQTT proxy nie dotyczy)" % (proxy, url, server)))
    else:
        out.append((OK, "proxy", "brak proxy dla %s" % server if not proxy else "%s omija proxy" % server))
    return out


def check_mqtt(server: str, report: dict, listen_s: float = 4.0, port: int = 1883) -> Tuple[List[Result], bool]:
    """Connects like the groups' program, reads the lab info and the hand stream, sends the report."""
    try:
        import paho.mqtt.client as mqtt
        from paho.mqtt.enums import CallbackAPIVersion
    except ImportError as exc:
        return [(FAIL, "biblioteka paho", "nie da się jej wczytać (%s); rozpakujcie zestaw jeszcze raz" % exc)], False

    connected = threading.Event()
    info = {}
    frames = []
    lock = threading.Lock()

    def on_connect(client, userdata, flags, reason, properties):
        if not reason.is_failure:
            client.subscribe([("gestmq/lab/info", 1), ("gestmq/detector/hand", 0)])
            connected.set()

    def on_message(client, userdata, message):
        with lock:
            if message.topic == "gestmq/lab/info":
                try:
                    info.update(json.loads(message.payload))
                except ValueError:
                    pass
            else:
                frames.append(time.monotonic())

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="gestlab-check-" + secrets.token_hex(3),
                         protocol=mqtt.MQTTv5)
    client.on_connect = on_connect
    client.on_message = on_message
    start = time.monotonic()
    try:
        client.connect(server, port, keepalive=10)
    except OSError as exc:
        return [(FAIL, "broker MQTT", "nie mogę się połączyć z %s:%d (%s)" % (server, port, exc))], False
    client.loop_start()
    try:
        if not connected.wait(5):
            return [(FAIL, "broker MQTT", "połączenie TCP jest, ale broker nie odpowiedział w 5 s")], False
        out = [(OK, "broker MQTT", "połączono z %s:%d w %.0f ms" % (server, port, (time.monotonic() - start) * 1000))]
        time.sleep(listen_s)
        with lock:
            groups = [g.get("id") for g in info.get("groups", [])]
            count = len(frames)
        if info:
            out.append((OK, "serwer laba", "działa; grupy: %s" % ", ".join(str(g) for g in groups)))
        else:
            out.append((WARN, "serwer laba", "brak gestmq/lab/info: usługa gestmq-lab na serwerze nie działa?"))
        if count:
            out.append((OK, "dłoń z kamery", "%d klatek w %.0f s (%.1f na sekundę)" % (count, listen_s, count / listen_s)))
        else:
            out.append((OK, "dłoń z kamery", "brak klatek: normalne, jeśli nikt nie pokazuje dłoni do kamery"))
        report["results"] = [list(r) for r in report["results"] + out]
        sent = client.publish("gestmq/preflight/" + report["host"], json.dumps(report, ensure_ascii=False),
                              qos=1, retain=True)
        sent.wait_for_publish(timeout=3)
        out.append((OK if sent.is_published() else WARN, "raport na serwerze",
                    "wysłany" if sent.is_published() else "nie dotarł w 3 s"))
        return out, sent.is_published()
    finally:
        client.disconnect()
        client.loop_stop()


def check_editors() -> Result:
    found = ["Notatnik"]
    if shutil.which("code"):
        found.append("VS Code")
    for path in (r"C:\Program Files\Notepad++\notepad++.exe", r"C:\Program Files (x86)\Notepad++\notepad++.exe"):
        if os.path.exists(path):
            found.append("Notepad++")
            break
    pythons = [p for p in (shutil.which("py"), shutil.which("python")) if p and "WindowsApps" not in p]
    if pythons:
        found.append("Python zainstalowany w systemie (IDLE): " + pythons[0])
    return OK, "edytory", ", ".join(found)


def run(server: str, group: Optional[str], here: str = HERE) -> Tuple[List[Result], dict]:
    results: List[Result] = [check_system(), check_folder(here)]
    mark = check_download_mark(here)
    if mark:
        results.append(mark)
    results.append(check_editors())
    results.append(check_address(server))
    broker_reachable = True
    for port, what, severity in PORTS:
        result = check_port(server, port, what, severity)
        results.append(result)
        if port == 1883:
            broker_reachable = result[0] == OK
    results.extend(check_http(server))
    report = {"v": 1, "ts": int(time.time() * 1000), "src": "sprawdz", "host": safe_host(),
              "group": group, "server": server, "results": [list(r) for r in results]}
    if broker_reachable:
        mqtt_results, _ = check_mqtt(server, report)
        results.extend(mqtt_results)
    report["results"] = [list(r) for r in results]
    return results, report


def safe_host() -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", socket.gethostname())[:40] or "komputer"


def render(results: List[Result], server: str, group: Optional[str]) -> str:
    lines = ["Sprawdzenie komputera %s, %s" % (socket.gethostname(), time.strftime("%Y-%m-%d %H:%M:%S")),
             "Serwer: %s, grupa: %s" % (server, group or "?"), ""]
    for status, what, details in results:
        lines.append("[%-5s] %-26s %s" % (status, what, details))
    problems = [r for r in results if r[0] == FAIL]
    warnings = [r for r in results if r[0] == WARN]
    lines.append("")
    if problems:
        lines.append("WYNIK: błędy: %d, uwagi: %d. Zróbcie zdjęcie tego ekranu dla prowadzącego."
                     % (len(problems), len(warnings)))
    elif warnings:
        lines.append("WYNIK: działa, uwagi: %d (opis wyżej)." % len(warnings))
    else:
        lines.append("WYNIK: wszystko gotowe.")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    server, group = read_main(os.path.join(HERE, "main.py"))
    if argv:
        server = argv[0]
    if not server:
        print("Brak adresu serwera: wpiszcie SERVER w main.py albo podajcie adres: sprawdz.bat 192.168.1.10")
        return 2
    print("Sprawdzam ten komputer (serwer %s), to potrwa ok. 15 s...\n" % server)
    results, _ = run(server, group)
    text = render(results, server, group)
    print(text)
    name = "raport-%s.txt" % safe_host()
    for folder in (HERE, tempfile.gettempdir()):
        try:
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text + "\n")
            print("\nRaport zapisany: %s" % os.path.join(folder, name))
            break
        except OSError:
            continue
    return 1 if any(r[0] == FAIL for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
