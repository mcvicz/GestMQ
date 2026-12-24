"""Builds docs/05-wyklad-slajdy.pdf from docs/wyklad/project (make slajdy).

    python docs/wyklad/slajdy_pdf.py CHROME OUT.pdf

The slides are the sections of the claude.ai deck; here they get plain page
styles, the fonts of the dashboard and no entrance animation, because Chrome
prints the first moment of an animation, when the cards are still invisible.
The arrows (x-connector) are drawn by claude.ai, so here they become SVG lines.
"""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "docs" / "wyklad" / "project"
HAND_PICTURE = "/_blob/af197f3118191a4b1a06e1e3b76b89e4"  # the hand on slide 15, an asset of the deck
VIEWER = """
@page { size: 1920px 1080px; margin: 0 }
* { margin: 0 }
.in { animation: none !important }
body { font: 32px/1.2 sans-serif; -webkit-print-color-adjust: exact; print-color-adjust: exact }
body > section { width: 1920px !important; height: 1080px !important; overflow: hidden !important;
  box-sizing: border-box !important; position: relative; isolation: isolate; break-after: page }
body > section:last-child { break-after: auto }
section[hidden], aside, noscript { display: none !important }
h1 { font-size: 96px; font-weight: 600 } h2 { font-size: 64px; font-weight: 600 } h3 { font-size: 44px; font-weight: 600 }
p, li, h1, h2, h3, td, th { overflow-wrap: break-word; text-wrap: pretty }
table { width: 100%; border-collapse: separate; border-spacing: 0; border: solid #0003; border-width: 2px 0 0 2px }
th, td { padding: .35em .6em; text-align: left; border: solid #0003; border-width: 0 2px 2px 0 }
x-shape, x-icon, x-embed { display: block }
"""


def arrow(match: re.Match) -> str:
    """<x-connector x1 y1 x2 y2 head="none|end|both" style> as an SVG line in the same place."""
    at = dict(re.findall(r'([\w-]+)="([^"]*)"', match[1]))
    colour = re.search(r"color:\s*(#\w+)", at.get("style", ""))
    colour = colour[1] if colour else "#8B92A2"
    head = at.get("head", "end")
    ends = (' marker-end="url(#tip)"' if head in ("end", "both") else "") + (
        ' marker-start="url(#tip)"' if head == "both" else "")
    dash = ' stroke-dasharray="8 8"' if "dashed" in at.get("style", "") else ""
    return (f'<svg style="position:absolute; left:0; top:0; width:1px; height:1px; overflow:visible">'
            f'<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
            f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{colour}"/></marker></defs>'
            f'<line x1="{at["x1"]}" y1="{at["y1"]}" x2="{at["x2"]}" y2="{at["y2"]}" stroke="{colour}" '
            f'stroke-width="3"{dash}{ends}/></svg>')


def main() -> None:
    chrome, out = sys.argv[1], Path(sys.argv[2]).resolve()
    slides = "\n".join((PROJECT / "slides" / f"{name}.html").read_text(encoding="utf-8")
                       for name in json.loads((PROJECT / "deck.json").read_text(encoding="utf-8"))["order"])
    slides = slides.replace(HAND_PICTURE, (ROOT / "lab" / "kit" / "dlon.png").as_uri())
    slides = re.sub(r"<x-connector([^>]*)>\s*</x-connector>", arrow, slides)
    fonts = (ROOT / "dashboard" / "fonts" / "fonts.css").as_uri()
    css = (PROJECT / "deck.css").read_text(encoding="utf-8")
    page = (f'<!doctype html><html lang="pl"><head><meta charset="utf-8"><link rel="stylesheet" href="{fonts}">'
            f"<style>{VIEWER}</style><style>{css}</style><style>.in {{ animation: none !important }}</style></head>"
            f"<body>{slides}</body></html>")
    with tempfile.TemporaryDirectory() as folder:
        html = Path(folder) / "slajdy.html"
        html.write_text(page, encoding="utf-8")
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
                        f"--print-to-pdf={out}", html.as_uri()], check=True, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
