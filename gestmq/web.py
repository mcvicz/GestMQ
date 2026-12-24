"""HTTP server for the dashboard and the student kit (port 8080).

    python -m gestmq.web [--bind 0.0.0.0] [--port 8080] [--kit dashboard/kit]

Static files come from dashboard/ (index.html, lab.html, mqtt.min.js). The kit:

    /kit/                    a page with one download per group and the
                             PowerShell line that prepares a lab PC
    /kit/<group>/<zip>       the kit with GROUP and SERVER filled in (also g0, the presenter)
    /kit/<zip>               the kit with SERVER filled in
    /kit/instrukcja.pdf      the students' instructions

SERVER is the address the browser (or PowerShell) used to reach this page, so
a kit downloaded from http://192.168.0.23:8080 connects to 192.168.0.23 and
nobody types an IP address. The big part of each zip (Python, paho, samples)
is built once by gestmq.tools.build_kit; the three small templated files are
appended to a copy of it per download, without recompressing anything.
"""

from __future__ import annotations

import argparse
import html
import io
import logging
import re
import zipfile
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .lab import LabConfig, config_path, fingers_pl, local_addresses
from .mqttio import setup_logging
from .tools.build_kit import KIT, TEMPLATED, TOP, ZIPS, personalize

log = logging.getLogger("gestmq.web")

ROOT = Path(__file__).resolve().parents[1]
HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}$")  # IPv4 or a host name, nothing that could break the source
ZIP_RE = re.compile(r"^/kit/(?:([a-z0-9_-]{1,16})/)?(gestlab(?:-windows)?\.zip)$")


def make_handler(dashboard: Path, kit: Path, config: LabConfig):
    @lru_cache(maxsize=2)
    def base_zip(name: str) -> bytes:
        return (kit / "base" / name).read_bytes()

    @lru_cache(maxsize=32)
    def templates() -> dict[str, bytes]:
        return {name: (KIT / name).read_bytes() for name in TEMPLATED}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(dashboard), **kwargs)

        def log_message(self, fmt, *args):  # journald, without the client's timestamp
            log.info("%s %s", self.address_string(), fmt % args)

        def end_headers(self):
            # pages change with every deploy; a projector browser must not keep an old copy
            self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def server_host(self) -> tuple[str, str]:
            """(host, host:port) as the client sees this server."""
            header = self.headers.get("Host", "")
            host, _, port = header.partition(":") if header.count(":") <= 1 else ("", "", "")
            if not HOST_RE.match(host) or (port and not port.isdigit()):
                host, port = local_addresses()[0], str(self.server.server_address[1])
            return host, f"{host}:{port}" if port and port != "80" else host

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in ("/kit", "/kit/"):
                return self.send_page()
            match = ZIP_RE.match(path)
            if match:
                return self.send_kit(match.group(1), match.group(2))
            return super().do_GET()

        def send_kit(self, group: str | None, name: str) -> None:
            if (group and group not in config.everyone) or name not in ZIPS or not (kit / "base" / name).is_file():
                return self.send_error(404, "no such kit")
            host, _ = self.server_host()
            buf = io.BytesIO(base_zip(name))
            with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as out:
                for file, data in templates().items():
                    out.writestr(f"{TOP}/{file}", personalize(file, data, host, group))
            body = buf.getvalue()
            download = name.replace("gestlab", f"gestlab-{group}") if group else name
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_page(self) -> None:
            host, origin = self.server_host()
            body = kit_page(host, origin, config, (kit / "base" / "gestlab-windows.zip").is_file(),
                            (kit / "instrukcja.pdf").is_file()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def kit_page(host: str, origin: str, config: LabConfig, windows: bool, manual: bool) -> str:
    zip_name = "gestlab-windows.zip" if windows else "gestlab.zip"
    cards = []
    for g in config.groups.values():
        url = f"http://{origin}/kit/{g.id}/{zip_name}"
        ps = ("$d=[Environment]::GetFolderPath('Desktop'); "
              f"iwr {url} -OutFile $env:TEMP\\gestlab.zip -UseBasicParsing; "
              "Expand-Archive $env:TEMP\\gestlab.zip $d -Force; ii \"$d\\gestlab\"")
        cards.append(f"""
  <section class="card" style="--c:{html.escape(g.color)}">
    <h2>{html.escape(g.name)} <small>({g.id})</small></h2>
    <p>Gest: <b>{html.escape(g.builtin)}</b> · liczba: <b>{fingers_pl(g.fingers)}</b></p>
    <p><a class="button" href="/kit/{g.id}/{zip_name}">Pobierz zestaw grupy {g.id}</a>
       {'<a href="/kit/' + g.id + '/gestlab.zip">bez Pythona</a>' if windows else ''}</p>
    <p class="muted">Przygotowanie stanowiska: PowerShell, wklej i Enter (folder <code>gestlab</code> na pulpicie):</p>
    <pre onclick="pick(this)">{html.escape(ps)}</pre>
  </section>""")
    manual_link = '<a class="button" href="/kit/instrukcja.pdf">Instrukcja (PDF)</a>' if manual else ""
    demo = (f'<p class="muted">Dla prowadzącego: <a href="/kit/{config.demo.id}/gestlab.zip">zestaw do pokazu '
            f"({config.demo.id})</a>.</p>") if config.demo else ""
    return f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>GestMQ: zestaw dla grup</title>
<style>
  :root {{ --bg:#f6f6f4; --card:#fff; --ink:#1d1d1b; --muted:#6b6b66; --line:#e2e1dc; --accent:#2563eb; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg:#161615; --card:#1f1f1d; --ink:#ececea; --muted:#9a9a94; --line:#33332f; }} }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; padding:16px; background:var(--bg); color:var(--ink); font:15px/1.45 system-ui, "Segoe UI", sans-serif; }}
  main {{ max-width: 980px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .grid {{ display:grid; gap:12px; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); margin-top: 12px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-top:6px solid var(--c); border-radius:10px; padding:12px 14px; min-width:0; }}
  h2 {{ font-size: 18px; margin: 0 0 4px; }} small {{ color: var(--muted); font-weight: 400; }}
  .muted {{ color: var(--muted); font-size: 13px; margin-bottom: 4px; }}
  .button {{ display:inline-block; padding:7px 12px; border-radius:6px; background:var(--accent); color:#fff; text-decoration:none; margin-right:8px; }}
  a {{ color: var(--accent); }}
  pre {{ white-space: pre-wrap; word-break: break-all; font: 12px/1.45 ui-monospace, Consolas, monospace; background: var(--bg);
         border: 1px solid var(--line); border-radius: 6px; padding: 8px; margin: 0; cursor: pointer; }}
</style></head><body><main>
<h1>GestMQ: zestaw dla grup</h1>
<p>Serwer: <b>{html.escape(host)}</b>. Zestaw ma ten adres i numer grupy już wpisane w <code>main.py</code>. {manual_link}</p>
<p class="muted">Po rozpakowaniu: <code>test.bat</code> sprawdza kod, <code>uruchom.bat</code> łączy się z serwerem.
Gdy Windows ostrzeże przed plikiem .bat, wybierz „Więcej informacji” i „Uruchom mimo to”.
Kliknięcie w komendę zaznacza ją do skopiowania.</p>
<div class="grid">{''.join(cards)}
</div>
{demo}</main>
<script>
function pick(el) {{
  const r = document.createRange(); r.selectNodeContents(el);
  const s = getSelection(); s.removeAllRanges(); s.addRange(r);
  try {{ document.execCommand("copy"); }} catch (e) {{}}
}}
</script></body></html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--dashboard", type=Path, default=ROOT / "dashboard")
    parser.add_argument("--kit", type=Path, default=ROOT / "dashboard" / "kit",
                        help="output of gestmq.tools.build_kit")
    args = parser.parse_args(argv)

    setup_logging()
    config = LabConfig.load(config_path())
    server = ThreadingHTTPServer((args.bind, args.port), make_handler(args.dashboard, args.kit, config))
    log.info("serving %s and the kit from %s on %s:%d", args.dashboard, args.kit, args.bind, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
