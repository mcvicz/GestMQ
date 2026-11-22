# GestMQ

Sterowanie gestami na Raspberry Pi 5: kamera rozpoznaje gest dłoni (MediaPipe), a zdarzenia trafiają przez broker MQTT (Mosquitto) do urządzeń, które na nie reagują. Działa offline, w sieci Wi-Fi wystawionej przez Pi.

## Start na Raspberry Pi: jedna komenda

1. Raspberry Pi Imager: **Raspberry Pi OS Lite 64-bit**, hostname `gestmq`, użytkownik, klucz SSH, domowe Wi-Fi (internet jest potrzebny tylko przy pierwszej instalacji).
2. Na laptopie w `~/.ssh/config`:
   ```
   Host gestmq
     HostName gestmq.local
     User <użytkownik>
   ```
3. Z katalogu repo:
   ```bash
   make deploy
   ```
   Kopiuje kod, instaluje Mosquitto, Pythona z zależnościami i model, zakłada unity systemd i profil sieci `GestMQ`, po czym wszystko uruchamia. Pierwszy raz trwa kilka minut (pobiera ok. 150 MB), kolejne razy kilkanaście sekund. Na końcu wypisuje adresy.
4. Otwórz **http://gestmq.local:8080**. Dashboard pokazuje status usług, kamerę, FPS, gesty i potwierdzenia. Przyciski „Symuluj gest” działają także bez kamery.
5. Na laptopie: `make laptop`. Gest (albo przycisk na dashboardzie) przełącza slajd, a dashboard pokazuje czas komendy i czas od klatki do potwierdzenia.

Kamera wykrywa się sama: najpierw moduł CSI (picamera2), potem kamera USB. Bez kamery detektor działa dalej, dashboard pokazuje „brak kamery”, a podłączenie kamery wystarczy, żeby ruszyła.

W sali, bez domowego Wi-Fi: 45 s po starcie Pi włącza własną sieć **GestMQ** (hasło `gestmq-demo`, zmiana: `make ap AP_PASSWORD=...`). Laptop łączy się do niej, dashboard jest pod http://10.42.0.1:8080, a klient laptopa: `make laptop BROKER=10.42.0.1`.

Sprawdzone na Debian Trixie arm64 w kontenerze (bez systemd i bez kamery): instalacja, broker, detector bez kamery, mapper, klient laptopa, dashboard. Na prawdziwym Raspberry Pi jeszcze nie testowaliśmy.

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
| `dashboard/` | strona na żywo (MQTT over WebSocket, `mqtt.js` w repo, działa offline) |
| `deploy/` | Mosquitto, systemd, Wi-Fi AP, `install.sh`, zależności dla Pi |
| `tests/` | testy jednostkowe i end-to-end przez prawdziwego Mosquitto |

## Protokół w skrócie

| Topic | Nadawca → odbiorca | QoS | Retain |
| --- | --- | --- | --- |
| `gestmq/detector/gesture` | detector (lub przycisk na dashboardzie) → mapper | 1 | nie |
| `gestmq/<urządzenie>/cmd` | mapper → urządzenie (Message Expiry 5 s, Response Topic, Correlation Data) | 1 | nie |
| `gestmq/<urządzenie>/ack` | urządzenie → mapper | 1 | nie |
| `gestmq/<usługa>/status` | każda usługa, także jako Last Will | 1 | tak |
| `gestmq/mapper/mode` | mapper → wszyscy | 1 | tak |
| `gestmq/detector/telemetry` | kamera, FPS, czas inferencji, temperatura CPU | 0 | nie |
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
make dev-dashboard  # terminal 5: http://localhost:8080
make fake           # zamiast kamery: sztuczne gesty co 2 s
mosquitto_sub -h localhost -v -t 'gestmq/#'   # podgląd całego ruchu
```

macOS pyta o dostęp do kamery dla terminala. Naciskanie klawiszy wymaga uprawnienia Accessibility dla terminala (Ustawienia systemowe → Prywatność i ochrona → Dostępność). Bez niego `pynput` nic nie zrobi. Do testów bez naciskania: `uv run python -m gestmq.clients.laptop --host localhost --dry-run`.

## Raspberry Pi: szczegóły

- Kod ląduje w `/opt/gestmq`, usługi działają jako użytkownik systemowy `gestmq`.
- Python: systemowy, venv z `--system-site-packages` (żeby `picamera2` z apt był widoczny). Paczki instaluje pip z `deploy/requirements-pi.txt`: wersje przypięte z `uv.lock` i sprawdzane hashami. Po zmianie zależności: `make requirements` (robi to też `make deploy`).
- Ustawienia: `/etc/gestmq/gestmq.env` (kamera, rozdzielczość, progi gestów). Kolejne deploye nie nadpisują tego pliku. Po zmianie: `sudo systemctl restart gestmq.target`.
- Sieć `GestMQ`: profil NetworkManagera `gestmq-ap` (2,4 GHz, WPA2, Pi = 10.42.0.1 z DHCP). Ręczne włączenie: `sudo nmcli connection up gestmq-ap` (zrywa sesję SSH przez Wi-Fi).

## systemd

| Unit | Rola |
| --- | --- |
| `gestmq.target` | cały stos, włączany przy starcie systemu |
| `gestmq-detector.service` | kamera i rozpoznawanie gestów, restart 2 s po awarii |
| `gestmq-mapper.service` | gest na komendę, potwierdzenia, opóźnienia |
| `gestmq-dashboard.service` | strona na porcie 8080 |
| `mosquitto.service` | broker: 1883 (MQTT), 9001 (WebSocket), konfiguracja w `/etc/mosquitto/conf.d/gestmq.conf` |
| `gestmq-wifi-fallback.timer` | 45 s po starcie włącza AP, jeśli Pi nie połączyło się ze znanym Wi-Fi |

```bash
systemctl status gestmq.target gestmq-detector gestmq-mapper gestmq-dashboard mosquitto
sudo systemctl restart gestmq.target          # cały stos
sudo systemctl stop gestmq-detector           # jedna usługa
journalctl -u gestmq-detector -f              # logi na żywo
journalctl -u gestmq-mapper --since "10 min ago"
systemctl list-timers gestmq-wifi-fallback.timer
sudo systemctl edit gestmq-detector           # nadpisanie ustawień unitu
```

Z laptopa to samo przez `make status` i `make logs`.
