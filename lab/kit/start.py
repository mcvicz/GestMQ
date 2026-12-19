"""Uruchamia program grupy, a błędy składni opisuje po polsku (używa go uruchom.bat).

    python start.py main.py [--test]

Python przy literówce w main.py pokazuje angielski komunikat i numer linii.
Ten plik najpierw sprawdza składnię main.py i, jeśli coś jest nie tak, mówi
po polsku, w której linii i co zwykle jest przyczyną. Gdy składnia jest
dobra, uruchamia main.py tak samo jak "python main.py".
"""

from __future__ import annotations

import os
import runpy
import sys

HINTS = {
    "expected an indented block": "po linii z dwukropkiem na końcu (def, if, for, else) następna linia "
                                  "musi być wcięta o 4 spacje głębiej",
    "unexpected indent": "ta linia ma wcięcie, którego nie powinno być; ustawcie ją równo z linią nad nią",
    "unindent does not match any outer indentation level": "wcięcie tej linii nie pasuje do żadnej linii "
                                                           "wyżej; ustawcie je równo (4 spacje na poziom)",
}


def explain(exc: SyntaxError, name: str) -> str:
    line = exc.lineno or 0
    text = (exc.text or "").rstrip("\r\n")
    message = str(exc.msg)
    if isinstance(exc, TabError):
        why = ("wcięcie miesza klawisz Tab ze spacjami; usuńcie wcięcie na początku tej linii "
               "i wpiszcie spacje (4 na każdy poziom), bez klawisza Tab")
    else:
        why = next((hint for key, hint in HINTS.items() if message.startswith(key)), None)
        if why is None:
            why = ("błąd składni; najczęściej brakuje dwukropka po if/for/def, nawias albo cudzysłów "
                   "nie jest zamknięty, albo jest = zamiast == w porównaniu")
    out = ["", "BŁĄD w pliku %s, linia %d: %s." % (name, line, why)]
    if text.strip():
        out.append("    " + text.expandtabs(4))
        if exc.offset and not isinstance(exc, IndentationError):
            out.append("    " + " " * (len(text[: exc.offset - 1].expandtabs(4))) + "^")
    out.append("(komunikat Pythona: %s)" % message)
    out.append("Poprawcie, zapiszcie plik (Ctrl+S) i uruchomcie jeszcze raz.")
    return "\n".join(out)


def main(argv: list | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    here = os.path.dirname(os.path.abspath(__file__))
    name = argv[0] if argv else "main.py"
    target = os.path.join(here, name)
    try:
        with open(target, encoding="utf-8-sig") as f:
            source = f.read()
    except UnicodeDecodeError:
        print("\nBŁĄD: %s nie jest zapisany jako UTF-8. W Notatniku: Plik, Zapisz jako, "
              "Kodowanie: UTF-8, Zapisz." % name)
        return 1
    except OSError as exc:
        print("\nBŁĄD: nie mogę otworzyć %s (%s)." % (target, exc))
        return 1
    try:
        compile(source, target, "exec")
    except SyntaxError as exc:
        print(explain(exc, name))
        return 1
    sys.argv = [target] + list(argv[1:])
    runpy.run_path(target, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
