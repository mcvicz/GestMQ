"""gestlab: biblioteka do laboratorium GestMQ (sterowanie gestami przez MQTT).

Wasz program (main.py) łączy się z brokerem MQTT na serwerze (Raspberry Pi),
dostaje z kamery punkty dłoni i sam decyduje, czy widać wasz gest. Jeśli tak,
wysyła zgłoszenie, a serwer sprawdza je po swojej stronie i odpowiada.

Przepływ danych (topic, QoS, kto do kogo):

  gestmq/detector/hand    QoS 0     kamera -> wy, ok. 15 klatek na sekundę
  gestmq/<grupa>/claim    QoS 1     wy -> serwer: "w klatce 1234 jest nasz gest"
  gestmq/<grupa>/result   QoS 1     serwer -> wy: OK albo dlaczego nie
  gestmq/<grupa>/status   retained  "online" po połączeniu; "offline" wysyła
                                    broker (Last Will), gdy program zniknie
  gestmq/lab/info         retained  adresy serwera i zadania grup
  gestmq/lab/scores       retained  punkty (dashboard na projektorze)

Dlaczego tak:
- Klatek jest dużo i liczy się tylko najnowsza, więc QoS 0 (bez potwierdzeń).
- Zgłoszenie nie może zginąć, więc QoS 1. Broker może je jednak dostarczyć
  dwa razy, dlatego każde ma numer (run, seq), a serwer liczy je raz.
- MQTT 5: zgłoszenie niesie Response Topic (gdzie odpowiedzieć) i Correlation
  Data (na które zgłoszenie to odpowiedź), jak żądanie i odpowiedź w HTTP.
- Retained: kto połączy się później (np. dashboard), od razu dostaje ostatni
  stan zamiast czekać na kolejną zmianę.

Ten plik wolno czytać i zmieniać (zadania dodatkowe). Wymaga Pythona 3.9+;
biblioteka paho-mqtt jest dołączona w folderze paho/.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import threading
import time
import traceback
from collections import Counter
from typing import Any, Callable, Dict, Optional

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from hand import Hand

STABLE_FRAMES = 3  # tyle klatek z rzędu musi pokazywać gest, zanim wyślemy zgłoszenie
STATUS_EVERY_S = 0.5  # jak często odświeżać linię stanu w konsoli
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
        self.task2_func: Optional[Callable[[Hand], bool]] = None
        self.task3_func: Optional[Callable[[Hand], int]] = None
        self.target: Optional[Dict[str, Any]] = None  # zadania tej grupy, z gestmq/lab/info
        self._streak = {"builtin": 0, "fingers": 0}
        self._pending: Dict[str, float] = {}  # id zgłoszenia -> czas wysłania
        self._lock = threading.Lock()
        self._last_status = 0.0
        self._last_error = ("", 0.0)
        self._hello_sent = False
        self._status_line = False
        self.client: Optional[mqtt.Client] = None

    # --- rejestracja zadań (dekoratory w main.py) -------------------------

    def task2(self, func: Callable[[Hand], bool]) -> Callable[[Hand], bool]:
        """Dekorator @lab.task2: funkcja(hand) -> True, gdy widać wasz gest MediaPipe."""
        self.task2_func = func
        return func

    def task3(self, func: Callable[[Hand], int]) -> Callable[[Hand], int]:
        """Dekorator @lab.task3: funkcja(hand) -> liczba wyprostowanych palców."""
        self.task3_func = func
        return func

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
        groups = {g["id"]: g for g in info.get("groups", [])}
        if self.group not in groups:
            self.say("Na serwerze nie ma grupy %r. Są: %s. Popraw GROUP w main.py."
                     % (self.group, ", ".join(groups)))
            return
        first = self.target is None
        self.target = groups[self.group]
        if first:
            self.say("Wasze zadania: zadanie 2 = %s, zadanie 3 = %s."
                     % (self.target["builtin"], fingers_pl(self.target["fingers"])))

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
        rtt = ", odpowiedź po %.0f ms" % ((time.monotonic() - sent) * 1000) if sent else ""
        latency = result.get("latency_ms")
        latency_text = ", od klatki %.0f ms" % latency if latency is not None else ""
        mark = "[OK]" if result.get("ok") else "[NIE]"
        points = result.get("points") or 0
        self.say("%s serwer, %s: %s (+%d pkt, razem %s%s%s)" % (
            mark, result.get("task"), result.get("reason"), points, result.get("total"),
            latency_text, rtt))

    # --- logika zadań -------------------------------------------------------

    def _check_frame(self, msg: Dict[str, Any], hand: Optional[Hand]) -> None:
        verdict2 = verdict3 = None
        if hand is not None:
            verdict2 = self._call(self.task2_func, hand)
            verdict3 = self._call(self.task3_func, hand)
        target = self.target or {}

        # zadanie 2: funkcja zwraca True przez STABLE_FRAMES klatek z rzędu
        if self._stable("builtin", verdict2 is True):
            self.claim("builtin", msg, gesture=hand.gesture if hand else None)
        # zadanie 3: wasza liczba palców przez STABLE_FRAMES klatek z rzędu
        hit = verdict3 is not None and verdict3 == target.get("fingers")
        if self._stable("fingers", hit):
            self.claim("fingers", msg, count=verdict3)

        now = time.monotonic()
        if now - self._last_status >= STATUS_EVERY_S:
            self._last_status = now
            if hand is None:
                line = "klatka %s | brak dłoni" % msg.get("frame")
            else:
                line = "klatka %s | MediaPipe: %s %.2f | zad.2: %s | zad.3: %s" % (
                    msg.get("frame"), hand.gesture, hand.score,
                    {True: "TAK", False: "nie", None: "-"}.get(verdict2, repr(verdict2)),
                    fingers_pl(verdict3) if isinstance(verdict3, int) else "-")
            sys.stdout.write("\r" + line[:110].ljust(110))
            sys.stdout.flush()
            self._status_line = True

    def _stable(self, task: str, hit: bool) -> bool:
        """True dokładnie raz, gdy warunek trwa STABLE_FRAMES klatek z rzędu."""
        self._streak[task] = self._streak[task] + 1 if hit else 0
        return self._streak[task] == STABLE_FRAMES

    def _call(self, func, hand: Hand):
        if func is None:
            return None
        try:
            return func(hand)
        except Exception:
            text = traceback.format_exc(limit=3)
            now = time.monotonic()
            if text != self._last_error[0] or now - self._last_error[1] > 5:
                self._last_error = (text, now)
                self.say("Błąd w waszej funkcji %s:\n%s" % (func.__name__, text))
            return None

    def claim(self, task: str, frame_msg: Optional[Dict[str, Any]] = None, **fields: Any) -> None:
        """Wysyła zgłoszenie do serwera (QoS 1, MQTT 5 Response Topic + Correlation Data)."""
        if self.client is None:
            return
        self.seq += 1
        claim_id = "%s-%s-%d" % (self.group, self.run_id, self.seq)
        payload = {
            "v": 1, "ts": int(time.time() * 1000), "src": self.group,
            "run": self.run_id, "seq": self.seq, "id": claim_id,
            "task": task, "show": self.show,
        }
        if frame_msg is not None:
            payload["frame_run"] = frame_msg.get("run")
            payload["frame"] = frame_msg.get("frame")
        payload.update(fields)
        props = Properties(PacketTypes.PUBLISH)
        props.ResponseTopic = self.topic("result")
        props.CorrelationData = claim_id.encode()
        self._pending[claim_id] = time.monotonic()
        self.client.publish(self.topic("claim"), json.dumps(payload, ensure_ascii=False),
                            qos=1, properties=props)
        where = " (klatka %s)" % payload.get("frame") if frame_msg else ""
        self.say("-> zgłoszenie: %s%s" % (task, where))

    # --- test offline -------------------------------------------------------

    def offline_test(self) -> None:
        """Wasze funkcje na nagranych dłoniach z folderu probki/, bez sieci i kamery."""
        folder = os.path.join(HERE, "probki")
        files = sorted(f for f in os.listdir(folder) if f.endswith(".jsonl"))
        target = self._offline_target()
        print("Test offline: wasze funkcje na nagranych dłoniach z folderu probki/")
        if target:
            print("Grupa %s: zadanie 2 = %s, zadanie 3 = %s"
                  % (self.group, target["builtin"], fingers_pl(target["fingers"])))
        print()
        print("%-14s %-13s %-12s %-16s %s" % ("próbka", "MediaPipe", "zad.2 TAK", "prawdziwa liczba", "zad.3 (wasza liczba)"))
        for name in files:
            frames = []
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        frames.append(json.loads(line))
            yes, counts, truth, gesture = 0, Counter(), Counter(), Counter()
            for msg in frames:
                hand = Hand.from_message(msg)
                if hand is None:
                    continue
                gesture[hand.gesture] += 1
                truth[(msg.get("label") or {}).get("count")] += 1
                if self._call(self.task2_func, hand) is True:
                    yes += 1
                counts[self._call(self.task3_func, hand)] += 1
            real = truth.most_common(1)[0][0] if truth else None
            mine = ", ".join("%s x%d" % (k, v) for k, v in counts.most_common(2))
            mark = "  OK" if counts and counts.most_common(1)[0][0] == real else "  <- inaczej"
            print("%-14s %-13s %-12s %-16s %s%s" % (
                name[:-6], gesture.most_common(1)[0][0] if gesture else "-",
                "%d/%d" % (yes, len(frames)), real, mine, mark))
        print()
        print("zad.2: TAK powinno wyjść tylko przy waszym geście. zad.3: wasza liczba = prawdziwa.")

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
