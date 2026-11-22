# GestMQ

Sterowanie gestami na Raspberry Pi 5: kamera rozpoznaje gest dłoni (MediaPipe), a zdarzenia trafiają przez broker MQTT (Mosquitto) do urządzeń, które na nie reagują. Działa offline, w sieci Wi-Fi wystawionej przez Pi.

## Dokumenty

- [01 — koncepcja: sprzęt i architektura](docs/01-koncepcja-sprzet-i-architektura.pdf)
- [02 — plan MVP: protokoły, checkpointy, harmonogram](docs/02-plan-mvp.pdf)

## Struktura

| Ścieżka | Co robi |
| --- | --- |
| `gestmq/detector.py` | kamera + MediaPipe, publikuje `gestmq/detector/gesture` i telemetrię |
| `gestmq/mapper.py` | gest na komendę, śledzi potwierdzenia, mierzy opóźnienia |
| `gestmq/clients/laptop.py` | komendy na strzałki (slajdy), odsyła potwierdzenie |
| `gestmq/protocol.py` | topici, QoS, format wiadomości v1 |
| `gestmq/mqttio.py` | połączenie MQTT 5: Last Will, status, ponowne łączenie |
| `gestmq/tools/fake_detector.py` | sztuczne gesty do testów bez kamery |
| `deploy/` | Mosquitto, systemd, Wi-Fi AP, `install.sh` |
| `tests/` | testy jednostkowe i end-to-end przez prawdziwego Mosquitto |

## Protokół w skrócie

| Topic | Nadawca → odbiorca | QoS | Retain |
| --- | --- | --- | --- |
| `gestmq/detector/gesture` | detector → mapper | 1 | nie |
| `gestmq/<urządzenie>/cmd` | mapper → urządzenie (Message Expiry 5 s, Response Topic, Correlation Data) | 1 | nie |
| `gestmq/<urządzenie>/ack` | urządzenie → mapper | 1 | nie |
| `gestmq/<usługa>/status` | każda usługa, także jako Last Will | 1 | tak |
| `gestmq/mapper/mode` | mapper → wszyscy | 1 | tak |
| `gestmq/detector/telemetry` | FPS, czas inferencji, temperatura CPU | 0 | nie |
| `gestmq/mapper/telemetry` | czas komendy i czas od klatki do potwierdzenia | 0 | nie |

Szczegóły: docstring w `gestmq/protocol.py` i dokument 02.

## Na laptopie, bez Raspberry Pi

```bash
brew install mosquitto
make setup          # uv sync: zależności, także MediaPipe
make test
make dev-broker     # terminal 1: lokalny broker (tylko localhost)
make dev-mapper     # terminal 2
make dev-laptop     # terminal 3: naciska strzałki
make dev-detector   # terminal 4: kamera laptopa z podglądem (q zamyka)
make fake           # zamiast kamery: sztuczne gesty co 2 s
mosquitto_sub -h localhost -v -t 'gestmq/#'   # podgląd całego ruchu
```

macOS pyta o dostęp do kamery dla terminala. Naciskanie klawiszy wymaga uprawnienia Accessibility dla terminala (Ustawienia systemowe → Prywatność i ochrona → Dostępność). Bez niego `pynput` nic nie zrobi. Do testów bez naciskania: `uv run python -m gestmq.clients.laptop --host localhost --dry-run`.

## Raspberry Pi

1. Raspberry Pi Imager: Raspberry Pi OS Lite 64-bit, hostname `gestmq`, użytkownik, klucz SSH, domowe Wi-Fi (potrzebne raz, do instalacji).
2. Na laptopie w `~/.ssh/config`:
   ```
   Host gestmq
     HostName gestmq.local
     User <użytkownik>
   ```
3. `make deploy`: kopiuje kod, instaluje Mosquitto, uv, Pythona i MediaPipe, pobiera model, instaluje unity systemd i uruchamia usługi. Można powtarzać po każdej zmianie.
4. `make ap`: tworzy sieć Wi-Fi `GestMQ` (hasło `gestmq-demo`, własne jako argument skryptu). Profil się nie włącza od razu, więc sesja SSH przez Wi-Fi nie zostanie zerwana. Po restarcie bez domowego Wi-Fi timer po 45 s włącza AP; Pi ma wtedy adres `10.42.0.1`.
5. Ustawienia: `/etc/gestmq/gestmq.env` (kamera, rozdzielczość, progi). Po zmianie: `sudo systemctl restart gestmq.target`.

Kamera CSI: `GESTMQ_CAMERA=picamera2`. `picamera2` jest tylko w apt (`python3-picamera2`), więc wymaga venv z `--system-site-packages`. Tej ścieżki jeszcze nie testowaliśmy; dorobimy ją w CP2, jeśli dostaniemy moduł CSI.

## systemd

| Unit | Rola |
| --- | --- |
| `gestmq.target` | cały stos, włączany przy starcie systemu |
| `gestmq-detector.service` | kamera i rozpoznawanie gestów, restart 2 s po awarii |
| `gestmq-mapper.service` | gest na komendę, potwierdzenia, opóźnienia |
| `mosquitto.service` | broker (konfiguracja w `/etc/mosquitto/conf.d/gestmq.conf`) |
| `gestmq-wifi-fallback.timer` | 45 s po starcie włącza AP, jeśli Pi nie połączyło się ze znanym Wi-Fi |

```bash
systemctl status gestmq.target gestmq-detector gestmq-mapper mosquitto
sudo systemctl restart gestmq.target          # cały stos
sudo systemctl stop gestmq-detector           # jedna usługa
journalctl -u gestmq-detector -f              # logi na żywo
journalctl -u gestmq-mapper --since "10 min ago"
systemctl list-timers gestmq-wifi-fallback.timer
sudo systemctl edit gestmq-detector           # nadpisanie ustawień unitu
```

Z laptopa to samo przez `make status` i `make logs`.
