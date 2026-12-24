"""gestlab: biblioteka do laboratorium GestMQ (sterowanie gestami przez MQTT).

Wasz program (main.py) łączy się z brokerem MQTT na serwerze (Raspberry Pi),
dostaje z kamery punkty dłoni i sam decyduje, co widać. Tu jest wszystko, czego
w main.py nie piszecie: połączenie, odbieranie klatek, zgłoszenia i test.

Przepływ danych (topic, QoS, kto do kogo):

  gestmq/detector/hand    QoS 0     kamera -> wy, kilkanaście klatek na sekundę
  gestmq/led/cmd          QoS 0/1   wy -> diody (i serwer): zadanie 1
  gestmq/<grupa>/claim    QoS 1     wy -> serwer: "w klatce 1234 jest nasz gest"
  gestmq/<grupa>/pin      QoS 1     wy -> serwer: PIN do sejfu, zadanie 4
  gestmq/<grupa>/result   QoS 1     serwer -> wy: OK albo dlaczego nie
  gestmq/<grupa>/status   retained  "online" po połączeniu; "offline" wysyła
                                    broker (Last Will), gdy program zniknie
  gestmq/lab/info         retained  adresy serwera i zadania grup
  gestmq/lab/safe         retained  sejf albo wyścig: czy trwa, czyja kolej, ile cyfr już było
  gestmq/lab/scores       retained  kto co zaliczył (dashboard na projektorze)

Dlaczego tak:
- Klatek jest dużo i liczy się tylko najnowsza, więc QoS 0 (bez potwierdzeń).
- Zgłoszenie i PIN nie mogą zginąć, więc QoS 1. Broker może je jednak dostarczyć
  dwa razy, dlatego każda wiadomość ma numer (run, seq), a serwer liczy ją raz.
- MQTT 5: zgłoszenie niesie Response Topic (gdzie odpowiedzieć) i Correlation
  Data (na które zgłoszenie to odpowiedź), jak żądanie i odpowiedź w HTTP.
- Retained: kto połączy się później (np. dashboard), od razu dostaje ostatni
  stan zamiast czekać na kolejną zmianę.

Wymaga Pythona 3.9+; biblioteka paho-mqtt jest dołączona w folderze paho/.
"""

from __future__ import annotations

import inspect
import json
import os
import secrets
import sys
import threading
import time
import traceback
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from hand import DigitReader, Hand

STABLE_FRAMES = 3  # tyle klatek z rzędu musi pokazywać gest, zanim wyślemy zgłoszenie
STATUS_EVERY_S = 0.5  # jak często odświeżać linię stanu w konsoli
ANSWER_WAIT_S = 3.0  # po tylu sekundach bez odpowiedzi serwera program podpowiada, co sprawdzić
BLANK = "___"  # puste miejsce do uzupełnienia w main.py
TASK_NAMES = {"hello": "powitanie", "led": "zadanie 1", "builtin": "zadanie 2",
              "fingers": "zadanie 3", "thumb": "bonus", "safe": "zadanie 4"}
ALL_TASKS = 4
HERE = os.path.dirname(os.path.abspath(__file__))

try:  # konsola Windows bez UTF-8 nie wysypie się na polskich znakach
    sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
except (AttributeError, ValueError):
    pass


def fingers_pl(n: Optional[int]) -> str:
    if n is None:
        return "?"
    if n == 1:
        return "1 palec"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "%d palce" % n
    return "%d palców" % n


def blank_line(func: Callable) -> Optional[int]:
    """Numer linii, w której funkcja ma jeszcze puste miejsce ___ (komentarze się nie liczą)."""
    try:
        lines, start = inspect.getsourcelines(func)
    except (OSError, TypeError):
        return None
    for n, line in enumerate(lines):
        if BLANK in line.split("#", 1)[0]:
            return start + n
    return None


class Lab:
    """Połączenie waszej grupy z serwerem laboratorium."""

    def __init__(self, group: str, server: str, port: int = 1883,
                 text: str = "", emoji: str = "", color: str = "") -> None:
        self.group = group.strip().lower()
        self.server = server.strip()
        self.port = port
        self.show = {"text": text, "emoji": emoji, "color": color}
        self.run_id = secrets.token_hex(3)  # nowy przy każdym uruchomieniu
        self.seq = 0
        self.funcs: Dict[str, Callable] = {}  # wasze funkcje z main.py: task1 ... task4, bonus
        self.blanks: Dict[str, int] = {}  # funkcja -> linia, w której zostało ___
        self.target: Optional[Dict[str, Any]] = None  # zadania tej grupy, z gestmq/lab/info
        self._streak = {"builtin": 0, "fingers": 0, "thumb": 0, "folded": 0}
        self._folded: Optional[Tuple[Any, Any]] = None  # ostatnia klatka ze schowanym kciukiem
        self._done: Set[str] = set()  # zaliczone, więc nie zgłaszamy ich drugi raz
        self._safe: Dict[str, Any] = {"on": False, "round": None}
        self._digits: List[int] = []  # cyfry odczytane w tej rundzie sejfu
        self._reader = DigitReader()
        self._pending: Dict[str, Tuple[float, str]] = {}  # id wiadomości -> czas wysłania, topic
        self._captured: Optional[List[Tuple[str, Any, int]]] = None  # test: wiadomości zamiast wysyłki
        self._lock = threading.Lock()
        self._last_status = 0.0
        self._last_error = ("", 0.0)
        self._hello_sent = False
        self._status_line = False
        self.client: Optional[mqtt.Client] = None

    # --- rejestracja zadań (dekoratory w main.py) -------------------------

    def _register(self, name: str, func: Callable) -> Callable:
        self.funcs[name] = func
        line = blank_line(func)
        if line:
            self.blanks[name] = line
        return func

    def task1(self, func: Callable[[], Any]) -> Callable[[], Any]:
        """@lab.task1: funkcja() wywoływana raz, zaraz po połączeniu; ma zapalić diody grupy."""
        return self._register("task1", func)

    def task2(self, func: Callable[[Hand], bool]) -> Callable[[Hand], bool]:
        """@lab.task2: funkcja(hand) -> True, gdy widać wasz gest MediaPipe."""
        return self._register("task2", func)

    def task3(self, func: Callable[[Hand], int]) -> Callable[[Hand], int]:
        """@lab.task3: funkcja(hand) -> liczba wyprostowanych palców bez kciuka."""
        return self._register("task3", func)

    def task4(self, func: Callable[[List[int]], Any]) -> Callable[[List[int]], Any]:
        """@lab.task4: funkcja(cyfry) wywoływana po każdej nowej cyfrze PIN-u; ma wysłać gotowy PIN."""
        return self._register("task4", func)

    def bonus(self, func: Callable[[Hand], bool]) -> Callable[[Hand], bool]:
        """@lab.bonus: funkcja(hand) -> True, gdy kciuk jest wystawiony."""
        return self._register("bonus", func)

    @property
    def led(self) -> Optional[int]:
        """Numer diod waszej grupy (liczony od zera), podany przez serwer."""
        return (self.target or {}).get("led")

    # --- uruchomienie -------------------------------------------------------

    def run(self) -> None:
        """Start programu: z --test sprawdza funkcje offline, bez niego łączy się z serwerem."""
        if "--test" in sys.argv[1:]:
            self.offline_test()
            return
        self.say("Grupa %s, serwer %s:%d. Zatrzymanie: Ctrl+C." % (self.group, self.server, self.port))
        client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id="gestlab-%s-%s" % (self.group, self.run_id),
            protocol=mqtt.MQTTv5,
        )
        self.client = client
        # Last Will: jeśli program zniknie bez pożegnania (zamknięte okno, padła
        # sieć), broker sam opublikuje "offline" w naszym imieniu
        client.will_set(self.topic("status"), b"offline", qos=1, retain=True)
        client.reconnect_delay_set(min_delay=1, max_delay=10)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.message_callback_add("gestmq/detector/hand", self._on_hand)
        client.message_callback_add("gestmq/lab/info", self._on_info)
        client.message_callback_add("gestmq/lab/safe", self._on_safe)
        client.message_callback_add("gestmq/lab/scores", self._on_scores)
        client.message_callback_add(self.topic("result"), self._on_result)
        try:
            client.connect(self.server, self.port, keepalive=10)
        except OSError as exc:
            self.say("Nie mogę połączyć się z %s:%d (%s)." % (self.server, self.port, exc))
            self.say("Sprawdźcie SERVER w main.py (adres jest na projektorze) i czy jesteście w tej samej sieci.")
            return
        client.loop_start()
        try:
            while True:
                time.sleep(0.2)
                self._check_pending()
        except KeyboardInterrupt:
            pass
        finally:
            self.say("Rozłączam (status offline).")
            info = client.publish(self.topic("status"), b"offline", qos=1, retain=True)
            try:
                info.wait_for_publish(timeout=2)
            except (RuntimeError, ValueError):
                pass
            client.disconnect()
            client.loop_stop()

    def topic(self, kind: str) -> str:
        return "gestmq/%s/%s" % (self.group, kind)

    # --- MQTT ---------------------------------------------------------------

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            self.say("Broker odmówił połączenia: %s" % reason_code)
            return
        self.say("Połączono z brokerem %s:%d." % (self.server, self.port))
        client.publish(self.topic("status"), b"online", qos=1, retain=True)
        client.subscribe([
            ("gestmq/detector/hand", 0),
            ("gestmq/lab/info", 1),
            ("gestmq/lab/safe", 1),
            ("gestmq/lab/scores", 1),
            (self.topic("result"), 1),
        ])
        if not self._hello_sent:
            self._hello_sent = True
            self.claim("hello")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self.say("Rozłączono (%s), łączę ponownie..." % reason_code)

    def _on_info(self, client, userdata, message) -> None:
        info = self._decode(message.payload)
        if not info:
            return
        groups = {g["id"]: g for g in info.get("groups", []) + [info.get("demo")] if g}
        if self.group not in groups:
            self.say("Na serwerze nie ma grupy %r. Są: %s. Popraw GROUP w main.py."
                     % (self.group, ", ".join(groups)))
            return
        first = self.target is None
        self.target = groups[self.group]
        if not first:
            return
        self.say("Wasz gest: %s. Wasza liczba: %s." % (self.target["builtin"], fingers_pl(self.target["fingers"])))
        if "task1" in self.blanks:
            self.say("Zadanie 1 czeka: w main.py, w linii %d, zostało puste miejsce %s."
                     % (self.blanks["task1"], BLANK))
        else:
            self._call("task1")

    def _on_safe(self, client, userdata, message) -> None:
        safe = self._decode(message.payload)
        if not safe:
            return
        with self._lock:
            old, self._safe = self._safe, safe
            if all(safe.get(k) == old.get(k) for k in ("mode", "on", "round")):
                return
            self._digits, self._reader = [], DigitReader()  # nowa runda: czytamy PIN od początku
        if not safe.get("on"):
            return
        if safe.get("mode") != "race":
            self.say("Sejf: nowa runda, czekam na cyfry.")
        elif self._my_turn():
            self.say("Wyścig: wasza kolej! Pokażcie palcami: %s" % " ".join(map(str, safe.get("pin") or [])))
        else:
            self.say("Wyścig: teraz grupa %s." % safe.get("group"))

    def _my_turn(self) -> bool:
        """Czy czytamy teraz cyfry: w sejfie wszyscy, w wyścigu tylko grupa, która jest przy kamerze."""
        return bool(self._safe.get("on")) and (self._safe.get("mode") != "race" or self._safe.get("group") == self.group)

    def _on_scores(self, client, userdata, message) -> None:
        """Prowadzący wyzerował tablicę: zgłaszamy zadania od nowa."""
        done = ((self._decode(message.payload) or {}).get("scores") or {}).get(self.group, {}).get("done")
        if done is not None:
            self._done = {task for task in self._done if done.get(task)}

    def _on_hand(self, client, userdata, message) -> None:
        msg = self._decode(message.payload)
        if not msg:
            return
        hand = Hand.from_message(msg)
        with self._lock:
            self._check_frame(msg, hand)

    def _on_result(self, client, userdata, message) -> None:
        result = self._decode(message.payload)
        if not result:
            return
        correlation = getattr(message.properties, "CorrelationData", None)
        claim_id = result.get("id") or (correlation.decode() if correlation else None)
        sent = self._pending.pop(claim_id, None)
        times = []
        if result.get("latency_ms") is not None:
            times.append("od klatki %.0f ms" % result["latency_ms"])
        if sent:
            times.append("odpowiedź po %.0f ms" % ((time.monotonic() - sent[0]) * 1000))
        task = result.get("task")
        if result.get("ok"):
            self._done.add(task)
        text = "%s %s: %s" % ("[OK]" if result.get("ok") else "[NIE]", TASK_NAMES.get(task, task), result.get("reason"))
        if result.get("first") and task != "thumb":
            text += "  Macie %s z %d zadań." % (result.get("done"), ALL_TASKS)
        self.say(text + ("  (%s)" % ", ".join(times) if times else ""))

    def _check_pending(self) -> None:
        """Wiadomość bez odpowiedzi serwera: najczęściej literówka w topicu."""
        now = time.monotonic()
        for key, (sent, topic) in list(self._pending.items()):
            if now - sent > ANSWER_WAIT_S:
                self._pending.pop(key, None)
                self.say("Serwer nie odpowiedział na wiadomość wysłaną na topic %r. "
                         "Sprawdźcie, czy w topicu nie ma literówki." % topic)

    # --- logika zadań -------------------------------------------------------

    def _check_frame(self, msg: Dict[str, Any], hand: Optional[Hand]) -> None:
        verdict2 = verdict3 = None
        if hand is not None:
            verdict2 = self._call("task2", hand)
            verdict3 = self._call("task3", hand)
        target = self.target or {}

        # zadanie 2: funkcja zwraca True przez STABLE_FRAMES klatek z rzędu; zaliczonego już nie zgłaszamy
        if self._stable("builtin", verdict2 is True) and "builtin" not in self._done:
            self.claim("builtin", msg, gesture=hand.gesture if hand else None)
        # zadanie 3: wasza liczba palców przez STABLE_FRAMES klatek z rzędu
        hit = verdict3 is not None and verdict3 == target.get("fingers")
        if self._stable("fingers", hit) and "fingers" not in self._done:
            self.claim("fingers", msg, count=verdict3)
        if hand is not None and "thumb" not in self._done:
            self._check_thumb(msg, self._call("bonus", hand))
        # zadanie 4: liczba palców przytrzymana przez chwilę to kolejna cyfra
        if self._my_turn():
            self._read_digit(verdict3 if isinstance(verdict3, int) else None, msg.get("mono_ns") or 0)

        now = time.monotonic()
        if now - self._last_status >= STATUS_EVERY_S:
            self._last_status = now
            if hand is None:
                line = "klatka %s | brak dłoni" % msg.get("frame")
            else:
                line = "klatka %s | MediaPipe: %s %.2f | zad.2: %s | zad.3: %s" % (
                    msg.get("frame"), hand.gesture, hand.score,
                    "TODO" if "task2" in self.blanks else {True: "TAK", False: "nie", None: "-"}.get(verdict2, repr(verdict2)),
                    "TODO" if "task3" in self.blanks else fingers_pl(verdict3) if isinstance(verdict3, int) else "-")
            if self._my_turn():
                line += " | PIN: %s" % " ".join(map(str, self._digits + ["_"] * (4 - len(self._digits))))
            sys.stdout.write("\r" + line[:110].ljust(110))
            sys.stdout.flush()
            self._status_line = True

    def _check_thumb(self, msg: Dict[str, Any], out: Any) -> None:
        """Bonus: najpierw kciuk schowany (False), potem wystawiony (True), każde przez kilka klatek."""
        key = (msg.get("run"), msg.get("frame"))
        self._streak["folded"] = self._streak["folded"] + 1 if out is False else 0
        if self._streak["folded"] >= STABLE_FRAMES:
            self._folded = key
        if self._stable("thumb", out is True) and self._folded:
            self.claim("thumb", msg, folded_run=self._folded[0], folded_frame=self._folded[1])
            self._folded = None

    def _read_digit(self, count: Optional[int], mono_ns: int) -> None:
        digit = self._reader.feed(count, mono_ns)
        if digit is None or len(self._digits) >= 4:
            return
        name = "Sejf"
        if self._safe.get("mode") == "race":
            name, target = "Wyścig", self._safe.get("pin") or []
            if digit != target[len(self._digits)]:  # serwer też pomija złą cyfrę: tracicie tylko czas
                self.say("Wyścig: widzę %d, a teraz ma być %d" % (digit, target[len(self._digits)]))
                return
        self._digits.append(digit)
        self.say("%s: cyfra %d, razem %s" % (name, digit, self._digits))
        if len(self._digits) == 4 and "task4" in self.blanks:
            self.say("Zadanie 4 czeka: w main.py, w linii %d, zostało puste miejsce %s."
                     % (self.blanks["task4"], BLANK))
        self._call("task4", list(self._digits))

    def _stable(self, task: str, hit: bool) -> bool:
        """True dokładnie raz, gdy warunek trwa STABLE_FRAMES klatek z rzędu."""
        self._streak[task] = self._streak[task] + 1 if hit else 0
        return self._streak[task] == STABLE_FRAMES

    def _call(self, name: str, *args: Any) -> Any:
        """Wasza funkcja z main.py; None, gdy jej nie ma, ma puste miejsca albo zgłosiła błąd."""
        func = self.funcs.get(name)
        if func is None or name in self.blanks:
            return None
        try:
            return func(*args)
        except Exception as exc:
            text = self._explain(func, exc)
            now = time.monotonic()
            if text != self._last_error[0] or now - self._last_error[1] > 5:
                self._last_error = (text, now)
                self.say(text)
            return None

    @staticmethod
    def _explain(func: Callable, exc: Exception) -> str:
        """Błąd w waszej funkcji: linia z main.py, komunikat Pythona i podpowiedź."""
        file = func.__code__.co_filename
        lines = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename == file]
        where = ", linia %d:  %s" % (lines[-1].lineno, lines[-1].line) if lines else ""
        text = "BŁĄD w funkcji %s%s\n    %s: %s" % (func.__name__, where, type(exc).__name__, exc)
        name = getattr(exc, "name", None)
        if name is None and isinstance(exc, NameError) and "'" in str(exc):
            name = str(exc).split("'")[1]
        if isinstance(exc, NameError):
            text += '\n    Python nie zna nazwy %s. Literówka? A jeśli to tekst, dajcie go w cudzysłów: "%s"' % (name, name)
        return text

    def _envelope(self, **fields: Any) -> Dict[str, Any]:
        """Pola, które ma każda wasza wiadomość: kto, kiedy, numer i podpis na kafelek."""
        self.seq += 1
        payload = {
            "v": 1, "ts": int(time.time() * 1000), "src": self.group,
            "run": self.run_id, "seq": self.seq,
            "id": "%s-%s-%d" % (self.group, self.run_id, self.seq), "show": self.show,
        }
        payload.update(fields)
        return payload

    def publish(self, topic: str, message: Dict[str, Any], qos: int = 0) -> None:
        """Wysyła waszą wiadomość na topic, np. lab.publish("gestmq/led/cmd", {"action": "blink"}, qos=1)."""
        if self._captured is not None:
            self._captured.append((topic, message, qos))
            return
        if self.client is None:
            return
        payload = self._envelope(**message)
        self._pending[payload["id"]] = (time.monotonic(), topic)
        self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)
        self.say("-> %s  %s  QoS %d" % (topic, json.dumps(message, ensure_ascii=False), qos))

    def claim(self, task: str, frame_msg: Optional[Dict[str, Any]] = None, **fields: Any) -> None:
        """Wysyła zgłoszenie do serwera (QoS 1, MQTT 5 Response Topic + Correlation Data)."""
        if self.client is None:
            return
        payload = self._envelope(task=task, **fields)
        if frame_msg is not None:
            payload["frame_run"] = frame_msg.get("run")
            payload["frame"] = frame_msg.get("frame")
        props = Properties(PacketTypes.PUBLISH)
        props.ResponseTopic = self.topic("result")
        props.CorrelationData = payload["id"].encode()
        self._pending[payload["id"]] = (time.monotonic(), self.topic("claim"))
        self.client.publish(self.topic("claim"), json.dumps(payload, ensure_ascii=False),
                            qos=1, properties=props)
        if task != "hello":
            self.say("-> zgłoszenie, %s (klatka %s)" % (TASK_NAMES.get(task, task), payload.get("frame")))

    # --- test offline -------------------------------------------------------

    def offline_test(self) -> bool:
        """Sprawdza wasze funkcje bez sieci i kamery, na nagranych dłoniach z folderu probki/."""
        self.target = self._offline_target()
        print("Test bez kamery i sieci. Grupa %s" % self.group, end="")
        if self.target is None:
            print("\nNie ma takiej grupy. Popraw GROUP w main.py.")
            return False
        print(", wasz gest: %s, wasza liczba: %s.\n" % (self.target["builtin"], fingers_pl(self.target["fingers"])))
        self.samples = self._load_samples()
        good = True
        for title, name, check in (
            ("ZADANIE 1, diody", "task1", self._test_led), ("ZADANIE 2, gest", "task2", self._test_gesture),
            ("ZADANIE 3, palce", "task3", self._test_fingers), ("ZADANIE 4, sejf", "task4", self._test_safe),
            ("BONUS, kciuk", "bonus", self._test_thumb),
        ):
            if name not in self.funcs:
                problem = "brakuje funkcji z @lab.%s; weźcie main.py z zestawu jeszcze raz" % name
            elif name in self.blanks:
                problem = "do zrobienia: puste miejsce %s w linii %d" % (BLANK, self.blanks[name])
            else:
                self._last_error = ("", 0.0)
                problem = check()
                if self._last_error[0]:
                    problem = "funkcja zgłosiła błąd, opis powyżej"
            if name == "bonus" and problem:
                problem = "dla chętnych; " + problem
            elif problem:
                good = False
            print("%-18s %s" % (title, problem or "DOBRZE"))
        print("\n" + ("Wszystko działa. Teraz uruchom.bat i pokażcie dłoń do kamery." if good else
                      "Poprawcie pierwsze zadanie, które nie jest DOBRZE, zapiszcie (Ctrl+S) i uruchomcie test jeszcze raz."))
        return good

    def _load_samples(self) -> Dict[str, List[Dict[str, Any]]]:
        folder = os.path.join(HERE, "probki")
        samples = {}
        for name in sorted(f for f in os.listdir(folder) if f.endswith(".jsonl")):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                samples[name[:-6]] = [json.loads(line) for line in f if line.strip()]
        return samples

    def _sent_by(self, name: str, *args: Any) -> List[Tuple[str, Any, int]]:
        """Co funkcja wysłałaby przez lab.publish."""
        self._captured = []
        try:
            self._call(name, *args)
            return self._captured
        finally:
            self._captured = None

    def _test_led(self) -> Optional[str]:
        sent = self._sent_by("task1")
        if len(sent) != 1:
            return "funkcja ma wysłać jedną wiadomość przez lab.publish, a wysłała %d" % len(sent)
        topic, message, _ = sent[0]
        if topic != "gestmq/led/cmd":
            return "topic to %r, a diody słuchają na 'gestmq/led/cmd'" % topic
        if message.get("action") not in ("blink", "on", "off", "toggle"):
            return "diody nie znają polecenia %r; wpiszcie blink" % message.get("action")
        return None

    def _test_gesture(self) -> Optional[str]:
        ours, wrong, missed = self.target["builtin"], [], 0
        for name, frames in self.samples.items():
            for msg in frames:
                hand = Hand.from_message(msg)
                out = self._call("task2", hand)
                if out not in (True, False):
                    return "funkcja ma oddać True albo False, a oddała %r; sprawdźcie słowo return" % (out,)
                if hand.gesture == ours and not out:
                    missed += 1
                elif hand.gesture != ours and out and hand.gesture not in wrong:
                    wrong.append(hand.gesture)
        if missed:
            return "funkcja nie poznaje gestu %s; sprawdźcie wielkie litery i podkreślnik" % ours
        if wrong:
            return "funkcja oddaje True też przy innym geście: %s" % ", ".join(wrong)
        return None

    def _test_fingers(self) -> Optional[str]:
        rows, bad = [], 0
        for name, frames in self.samples.items():
            mine = Counter(self._call("task3", Hand.from_message(m)) for m in frames).most_common(1)[0][0]
            real = Counter(m["label"]["count"] for m in frames).most_common(1)[0][0]
            bad += mine != real
            rows.append("    %-13s wasz wynik: %-5s powinno być: %d   %s" % (name, mine, real, "ok" if mine == real else "ŹLE"))
        if not bad or self._last_error[0]:
            return None
        print("\n".join(["Palce na nagraniach (bez kciuka):"] + rows))
        return "zły wynik na %d z %d nagrań, tabela powyżej" % (bad, len(rows))

    def _test_safe(self) -> Optional[str]:
        pin = [3, 1, 4, 2]
        for n in range(1, 4):
            if self._sent_by("task4", pin[:n]):
                return "PIN wysłany za wcześnie, już po %d z 4 cyfr; sprawdźcie warunek if" % n
        sent = self._sent_by("task4", list(pin))
        if len(sent) != 1:
            return "po 4 cyfrach funkcja ma wysłać PIN przez lab.publish; sprawdźcie warunek if"
        topic, message, qos = sent[0]
        if topic != self.topic("pin"):
            return "topic to %r, a wasz sejf słucha na %r" % (topic, self.topic("pin"))
        if message.get("pin") != pin:
            return "w wiadomości ma być lista cyfr %s, a jest %r; wpiszcie nazwę listy: cyfry" % (pin, message.get("pin"))
        if qos == 0:
            return "z QoS 0 PIN może zginąć po drodze; ustawcie qos=1"
        return None

    def _test_thumb(self) -> Optional[str]:
        good = total = 0
        for frames in self.samples.values():
            for msg in frames:
                out = self._call("bonus", Hand.from_message(msg))
                total += 1
                good += out is msg["label"]["thumb"]
        # próg, nie 100%: przy Pointing_Up kciuk jest w pół drogi między zgiętym a wystawionym
        return None if good >= 0.9 * total else "dobry wynik w %d z %d klatek" % (good, total)

    def _offline_target(self) -> Optional[Dict[str, Any]]:
        try:
            with open(os.path.join(HERE, "zadania.json"), encoding="utf-8") as f:
                groups = {g["id"]: g for g in json.load(f)["groups"]}
            return groups.get(self.group)
        except (OSError, ValueError, KeyError):
            return None

    # --- pomocnicze -----------------------------------------------------------

    @staticmethod
    def _decode(payload: bytes) -> Optional[Dict[str, Any]]:
        try:
            msg = json.loads(payload)
        except (UnicodeDecodeError, ValueError):
            return None
        return msg if isinstance(msg, dict) else None

    def say(self, text: str) -> None:
        if self._status_line:
            sys.stdout.write("\n")
            self._status_line = False
        print(text)
        sys.stdout.flush()


def watch(server: str, callback: Callable[[Optional[Hand]], Any], port: int = 1883,
          per_second: float = 4.0) -> None:
    """Wywołuje callback(hand) dla klatek ze strumienia dłoni; hand to None, gdy nie ma dłoni.

    Najwyżej per_second razy na sekundę (kamera wysyła ok. 15 klatek, reszta
    jest pomijana, żeby dało się czytać wydruk). Nic nie wysyła do serwera.
    Bez połączenia z serwerem albo z --test pokazuje nagrane dłonie z probki/.
    """
    if "--test" in sys.argv[1:]:
        _replay_samples(callback, per_second)
        return
    last = [0.0]

    def on_message(client, userdata, message):
        now = time.monotonic()
        if now - last[0] < 1.0 / per_second:
            return
        last[0] = now
        msg = Lab._decode(message.payload)
        if msg is not None:
            _safe_call(callback, Hand.from_message(msg))

    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="gestlab-watch-" + secrets.token_hex(3),
                         protocol=mqtt.MQTTv5)
    client.on_message = on_message
    client.on_connect = lambda c, u, f, rc, p: c.subscribe("gestmq/detector/hand", 0)
    try:
        client.connect(server, port, keepalive=10)
    except OSError as exc:
        print("Nie mogę połączyć się z %s:%d (%s)." % (server, port, exc))
        print("Pokazuję nagrane dłonie z folderu probki/.\n")
        _replay_samples(callback, per_second)
        return
    print("Połączono z %s:%d, czekam na dłoń przed kamerą. Zatrzymanie: Ctrl+C." % (server, port))
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.disconnect()


def _replay_samples(callback: Callable[[Optional[Hand]], Any], per_second: float) -> None:
    folder = os.path.join(HERE, "probki")
    for name in sorted(f for f in os.listdir(folder) if f.endswith(".jsonl")):
        print("--- nagranie: %s" % name[:-6])
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            lines = [line for line in f if line.strip()][:5]
        for n, line in enumerate(lines, start=1):
            msg = json.loads(line)
            msg["frame"] = n
            _safe_call(callback, Hand.from_message(msg))
            time.sleep(1.0 / per_second)


def _safe_call(callback: Callable[[Optional[Hand]], Any], hand: Optional[Hand]) -> None:
    try:
        callback(hand)
    except Exception:
        print("Błąd w waszej funkcji:")
        traceback.print_exc(limit=3)


__all__ = ["Lab", "Hand", "fingers_pl", "watch"]
