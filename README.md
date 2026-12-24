# GestMQ

Sterowanie gestami na Raspberry Pi 5 (działa też na Pi 4): kamera rozpoznaje gest dłoni (MediaPipe), a zdarzenia trafiają przez broker MQTT (Mosquitto) do urządzeń, które na nie reagują. Działa offline, w sieci Wi-Fi wystawionej przez Pi.

Projekt jest prowadzony jako zajęcia: wykład, demo i laboratorium, w którym 4 grupy studentów piszą własne rozpoznawanie gestów jako klienci MQTT ([niżej](#laboratorium-dla-studentów)).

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
4. Otwórz **http://gestmq.local:8080**. Widok techniczny pokazuje status usług, kamerę, FPS, ruch MQTT, gesty, potwierdzenia i zaliczone zadania w czasie. Przyciski „Symuluj gest” działają także bez kamery. Widok na projektor: **http://gestmq.local:8080/lab.html**.
5. Na laptopie: `make laptop`. Otwarta dłoń przesunięta w lewo to następny slajd, w prawo poprzedni (w trybie Media: głośniej i ciszej); kciuk w górę i w dół działa jako zapas. Najpierw pokaż dłoń, potem ją przesuń. To samo robią przyciski na dashboardzie, a dashboard pokazuje czas komendy i czas od klatki do potwierdzenia.

Kamera wykrywa się sama: najpierw moduł CSI (picamera2, a na Pi 4 przez `rpicam-vid`), potem kamera USB. Bez kamery detektor działa dalej, dashboard pokazuje „brak kamery”, a podłączenie kamery wystarczy, żeby ruszyła. Każda kamera jest czytana w osobnym wątku, który trzyma tylko najnowszą klatkę, więc wolniejsze rozpoznawanie nie buduje opóźnienia.

### Raspberry Pi 4 i Pi 5

Ta sama karta SD działa w obu. Po przełożeniu karty do drugiej płytki wystarczy jedno `make deploy`: `install.sh` sprawdza procesor i sam przestawia środowisko oraz liczbę klatek z kamery.

| | Raspberry Pi 5 | Raspberry Pi 4 |
| --- | --- | --- |
| Procesor | Cortex-A76, ma rozszerzenie AES | Cortex-A72, bez AES |
| MediaPipe | 1.x na systemowym Pythonie 3.13 (`deploy/requirements-pi.txt`) | 1.x pada tam z SIGILL, więc 0.10.18 na Pythonie 3.12 z uv (`deploy/requirements-pi4.txt`) |
| Kamera CSI | picamera2; moduł od Pi 4 wymaga taśmy 22 na 15 pinów | `rpicam-vid` (picamera2 jest tylko dla systemowego Pythona) |
| Kamera USB | OpenCV, bez konfiguracji | OpenCV, bez konfiguracji |
| `GESTMQ_CAMERA_FPS` | 30 | 15 |
| Zmierzone rozpoznawanie | 28 ms na klatkę ze śledzoną dłonią, 32 ms bez dłoni (zdjęcia 640×480 w pętli) | 94 ms ze śledzoną dłonią (ok. 10 kl/s), 217 ms bez dłoni |

Kamera USB: dowolna kamera UVC (np. Logitech C270). Gdy daje mniej niż 30 klatek/s, w `/etc/gestmq/gestmq.env` ustaw `GESTMQ_CAMERA_FOURCC=MJPG`. Sprawdzenie kamer: `rpicam-hello --list-cameras` (CSI) i `ls /dev/v4l/by-id/` (USB). Kamera zamontowana do góry nogami albo na boku: `GESTMQ_ROTATE=180` (także 90 i 270). Na Pi 5 o liczbie klatek decyduje kamera: w naszej próbie z kamerą USB 320×240 było to 8–10 kl/s, mimo że samo rozpoznawanie nadąża za 30.

W sali, bez domowego Wi-Fi: 45 s po starcie Pi włącza własną sieć **GestMQ** (hasło `gestmq-demo`, zmiana: `make ap AP_PASSWORD=...`). Laptop łączy się do niej, dashboard jest pod http://10.42.0.1:8080, a klient laptopa: `make laptop BROKER=10.42.0.1`.

Sprawdzone na Raspberry Pi 4 (2 GB, kamera v1 OV5647) i na Raspberry Pi 5 (4 GB, kamera USB, moduł 8 diod), oba z Raspberry Pi OS Trixie. Własna sieć Wi-Fi `GestMQ` na Pi 5 włącza się i usługi są pod 10.42.0.1, ale żadne urządzenie jeszcze się do niej tam nie łączyło. Kamery CSI na Pi 5 nie sprawdziliśmy.

## Laboratorium dla studentów

Układ w sali: Pi z kamerą jest serwerem i łączy się kablem z siecią sali, w której są komputery grup. Laptop prowadzącego łączy się z Wi-Fi `GestMQ` z Pi (po 45 s od startu Pi bez znanej sieci Wi-Fi) i pokazuje na projektorze widok laba. Laptop nie wchodzi do sieci uczelni, a wykład i demo działają nawet bez sieci sali.

```
projektor ─HDMI─ laptop: lab.html, slajdy, klient demo
                    │ Wi-Fi „GestMQ” (10.42.0.1)
              Raspberry Pi: Mosquitto, kamera, detektor, mapper, serwer laba, LED-y
                    │ Ethernet (DHCP sali)
              komputery grup g1–g4: main.py z zestawu
```

Przebieg dla grupy:
1. Na pulpicie komputera jest folder `gestlab` z zestawem grupy. Przygotowanie stanowiska to jedna komenda PowerShell ze strony `http://<adres Pi>:8080/kit/` (osobna dla każdej grupy). Zestaw ma już wpisany adres serwera (ten, z którego go pobrano) i numer grupy oraz własnego Pythona dla Windows, więc nic nie trzeba instalować ani mieć uprawnień administratora.
2. Uzupełnia puste miejsca `___` w `main.py`, tylko między liniami TODO:
   - **zadanie 1, diody:** własne polecenie MQTT na `gestmq/led/cmd`, po którym mrugają diody grupy;
   - **zadanie 2, gest:** porównanie gestu MediaPipe z gestem grupy;
   - **zadanie 3, palce:** liczenie wyprostowanych palców z 21 punktów dłoni, bez kciuka;
   - **zadanie 4, sejf:** program czyta PIN pokazywany palcami i wysyła go na `gestmq/<grupa>/pin`;
   - **bonus:** kciuk.

   `test.bat` sprawdza funkcje offline, na nagranych dłoniach, i pisze, co poprawić. Punktów nie ma: na projektorze widać, które zadania grupa zaliczyła, a zaliczonego program nie wysyła drugi raz.
3. Program grupy odbiera strumień `gestmq/detector/hand` i wysyła zgłoszenie `gestmq/<grupa>/claim` z numerem klatki. Serwer laba (`gestmq/lab.py`) sprawdza tę klatkę u siebie (`gestmq/reference.py`), odpowiada na `gestmq/<grupa>/result`, zalicza zadanie i mruga diodami grupy. PIN porównuje z tym, który sam odczytał z tych samych klatek.
4. Finał to wyścig. Prowadzący wybiera grupę w `lab.html`, po odliczaniu projektor pokazuje wylosowaną sekwencję czterech cyfr i rusza zegar. Ktoś z grupy pokazuje ją palcami, program z zadania 4 ją wysyła, zegar staje. Zostaje najlepszy czas grupy.

Zajęcia są prowadzone krok po kroku: scenariusz z rozwiązaniami jest w [docs/07-prowadzenie-labu.md](docs/07-prowadzenie-labu.md).

Gesty i liczby palców grup są w `/etc/gestmq/lab.json` (wzór: `deploy/lab.json`). Po zmianie: `sudo systemctl restart gestmq-lab`, a zestaw przebuduje się przy następnym `make deploy`.

| Komenda (na laptopie) | Co robi |
| --- | --- |
| `make lab` | otwiera widok na projektor |
| `make groups BROKER=gestmq.local` | 4 grupy z rozwiązaniem wzorcowym naraz (próba bez studentów) |
| `make group G=g3 BROKER=...` | jedna grupa z rozwiązaniem wzorcowym |
| `make kamera` | podgląd z kamery Pi na laptopie z podpowiedziami, do ustawienia kamery (przez SSH, `q` kończy; detektor stoi w tym czasie) |
| `make pokaz BROKER=...` | czysty zestaw prowadzącego (grupa `g0`) do pokazywania zadań na projektorze; potem `make pokaz-test`, `pokaz-przyklad`, `pokaz-start` |
| `make replay NAME=3_palce` | odtwarza nagraną dłoń w strumieniu (też przyciski w `lab.html`); plan B bez kamery |
| `make record NAME=3_palce` | nagrywa prawdziwą dłoń z kamery do `lab/kit/probki/` |
| `make instrukcja` | składa kartkę dla grup (`docs/lab/instrukcja.html`) do PDF |
| `make slajdy` | składa slajdy (`docs/wyklad/project`) do PDF |
| `make scenariusz` | składa tekst wykładu do wydruku (`docs/09-scenariusz-wykladu.md`) |
| `make kit` | buduje zestaw lokalnie do `dist/kit` |
| `make server-local` | cały system na laptopie, dostępny z sieci: plan B bez Pi i serwer do testów na maszynach wirtualnych z Windows |

Próbki w `lab/kit/probki` są nagrane kamerą Raspberry Pi (moduł v1, OV5647): po 20 klatek na gest (`Open_Palm` i `Closed_Fist` kamerą USB, na Pi 5), z etykietą gestu MediaPipe i liczbą palców według `gestmq/reference.py`. Nowe nagrywa się przez `make record NAME=...`. Rozwiązanie wzorcowe jest w `lab/rozwiazanie/` i nie trafia do zestawu.

LED-y (opcjonalne): 4 zwykłe diody z rezystorami 220–330 Ω na pinach BCM 5, 6, 13, 19 (fizyczne 29, 31, 33, 35), masa na pinie 39. Moduł 8 diod (L0–L7) daje po dwie na grupę: w zadaniu 1 grupa miga obiema sama, zadanie 2 miga pierwszą, zadanie 3 drugą, a otwarty sejf obiema; ustawienia w `/etc/gestmq/gestmq.env` (`GESTMQ_LED_PINS=5,6,13,19,26,12,16,20`, `GESTMQ_LED_PER_GROUP=2`, `GESTMQ_LED_ACTIVE_HIGH=false` przy wspólnej anodzie zasilanej z 3,3 V). Bez diod `gestmq-led` tylko loguje, a `lab.html` pokazuje wirtualne diody.

## Dokumenty

- [01 — koncepcja: sprzęt i architektura](docs/01-koncepcja-sprzet-i-architektura.pdf)
- [02 — plan MVP: protokoły, checkpointy, harmonogram](docs/02-plan-mvp.pdf) (listopad 2026, stan przed realizacją)
- [03 — kartka dla grup, krok po kroku](docs/03-instrukcja-laboratoryjna.pdf) (strony 1–2 do druku dwustronnego; jest też w zestawie jako `instrukcja.pdf`; źródło: `docs/lab/instrukcja.html`)
- [04 — plan przeprowadzenia zajęć: przygotowania, dzień zajęć, demo krok po kroku, plan B](docs/04-plan-przeprowadzenia-zajec.md)
- [05 — slajdy wykładu, wersja robocza](docs/05-wyklad-slajdy.pdf) (źródło: `docs/wyklad/project`)
- [06 — próba w sali: co może nie zadziałać na komputerach i co wtedy](docs/06-proba-w-sali.md) (`sprawdz.bat`, `make sala`)
- [07 — prowadzenie labu: pokaz, kroki grup, rozwiązania, typowe kłopoty](docs/07-prowadzenie-labu.md)
- [08 — protokół: wiadomości z przykładami, QoS, przebiegi, pomiary](docs/08-protokol.md)
- [09 — scenariusz wykładu: tekst do każdego slajdu](docs/09-scenariusz-wykladu.md) (źródło: `docs/wyklad/scenariusz.py`)

## Struktura

| Ścieżka | Co robi |
| --- | --- |
| `gestmq/detector.py` | kamera + MediaPipe, publikuje gesty, strumień punktów dłoni i telemetrię |
| `gestmq/mapper.py` | gest na komendę (tryby: wykład, media, lab), potwierdzenia, opóźnienia |
| `gestmq/lab.py` | serwer laba: sprawdza zgłoszenia grup, sejf, wyścig, LED-y, odtwarzanie próbek |
| `gestmq/gestures.py` | jedno zdarzenie na gest; reguła na kciuk w górę i w dół z 21 punktów, gdy MediaPipe nie nazwie gestu; przesunięcie otwartej dłoni w bok (`Swipe_Left`, `Swipe_Right`); oba oznaczone polem `rule` |
| `gestmq/hand.py`, `gestmq/reference.py` | geometria dłoni (też w zestawie studentów), wzorcowe liczenie palców |
| `gestmq/clients/laptop.py` | komendy na klawisze: slajdy, pauza, głośność |
| `gestmq/clients/led.py` | diody grup na GPIO (bez GPIO tylko log) |
| `gestmq/web.py` | strona na porcie 8080: dashboard, widok laba, zestaw z wpisanym adresem i grupą |
| `gestmq/protocol.py` | topici, QoS, format wiadomości v1 |
| `gestmq/mqttio.py` | połączenie MQTT 5: Last Will, status, ponowne łączenie |
| `gestmq/tools/` | sztuczne gesty, budowa zestawu, nagrywanie próbek |
| `lab/kit/` | zestaw dla studentów: `gestlab.py`, `main.py`, próbki, instrukcja `CZYTAJ.txt` |
| `lab/rozwiazanie/` | rozwiązanie wzorcowe dla prowadzących |
| `dashboard/` | `index.html` (widok techniczny) i `lab.html` (projektor: grupy, zgłoszenia, dłoń z kamery); MQTT over WebSocket, działa offline |
| `deploy/` | Mosquitto, systemd, Wi-Fi AP, `install.sh`, zależności dla Pi, `lab.json` |
| `tests/` | testy jednostkowe i end-to-end przez prawdziwego Mosquitto |

## Protokół w skrócie

| Topic | Nadawca → odbiorca | QoS | Retain |
| --- | --- | --- | --- |
| `gestmq/detector/gesture` | detector (lub przycisk na dashboardzie) → mapper | 1 | nie |
| `gestmq/detector/hand` | detector → grupy, serwer laba, dashboard: 21 punktów dłoni, do 15/s | 0 | nie |
| `camera/view`, `camera/viewer` | detector → lab.html: mały obraz z kamery (JPEG, 8/s), tylko gdy strona o niego prosi; `GESTMQ_VIEW_HZ=0` wyłącza | 0 | nie |
| `gestmq/<grupa>/claim` | grupa → serwer laba (Response Topic, Correlation Data) | 1 | nie |
| `gestmq/<grupa>/pin` | grupa → serwer laba: PIN do sejfu albo sekwencja w wyścigu | 1 | nie |
| `gestmq/lab/safe` | serwer laba → wszyscy: runda sejfu (ile cyfr odczytano, kto otworzył) albo wyścig (czyja kolej, sekwencja, czas) | 1 | tak |
| `gestmq/<grupa>/result` | serwer laba → grupa: OK albo powód, opóźnienie | 1 | nie |
| `gestmq/lab/info`, `gestmq/lab/scores` | serwer laba → wszyscy: adresy, zadania grup, co już zaliczyły i najlepszy czas | 1 | tak |
| `gestmq/lab/control`, `gestmq/mapper/control` | dashboard → serwer laba / mapper: zerowanie, odtwarzanie, sejf, wyścig, tryb | 1 | nie |
| `gestmq/<urządzenie>/cmd` | mapper → urządzenie (Message Expiry 5 s, Response Topic, Correlation Data) | 1 | nie |
| `gestmq/<urządzenie>/ack` | urządzenie → mapper | 1 | nie |
| `gestmq/<usługa>/status` | każda usługa, także jako Last Will | 1 | tak |
| `gestmq/mapper/mode` | mapper → wszyscy | 1 | tak |
| `gestmq/detector/telemetry` | kamera, FPS, czas inferencji, temperatura CPU | 0 | nie |
| `gestmq/mapper/telemetry` | czas komendy i czas od klatki do potwierdzenia | 0 | nie |

Szczegóły i przykłady wiadomości: [docs/08-protokol.md](docs/08-protokol.md).

## Na laptopie, bez Raspberry Pi

```bash
brew install mosquitto
make setup          # uv sync: zależności, także MediaPipe
make test
make dev-broker     # terminal 1: lokalny broker (tylko localhost)
make dev-mapper     # terminal 2
make dev-laptop     # terminal 3: naciska strzałki
make dev-detector   # terminal 4: kamera laptopa z podglądem (q zamyka)
make dev-dashboard  # terminal 5: http://localhost:8080 (lab: /lab.html)
make dev-lab        # terminal 6: serwer laba
make groups BROKER=localhost   # terminal 7: 4 grupy z rozwiązaniem wzorcowym
make replay NAME=Victory BROKER=localhost   # nagrana dłoń zamiast kamery
make fake           # zamiast kamery: sztuczne gesty co 2 s
mosquitto_sub -h localhost -v -t 'gestmq/#'   # podgląd całego ruchu
```

macOS pyta o dostęp do kamery dla terminala. Naciskanie klawiszy wymaga uprawnienia Accessibility dla terminala (Ustawienia systemowe → Prywatność i ochrona → Dostępność). Bez niego `pynput` nic nie zrobi. Do testów bez naciskania: `uv run python -m gestmq.clients.laptop --host localhost --dry-run`.

## Raspberry Pi: szczegóły

- Kod ląduje w `/opt/gestmq`, usługi działają jako użytkownik systemowy `gestmq`.
- Python: systemowy, venv z `--system-site-packages` (żeby `picamera2` z apt był widoczny). Paczki instaluje pip z `deploy/requirements-pi.txt`: wersje przypięte z `uv.lock` i sprawdzane hashami. Po zmianie zależności: `make requirements` (robi to też `make deploy`).
- Wentylator Pi 5: `deploy/pi5-fan.sh` (uruchamia go `install.sh`) włącza go na stałe na pełne obroty, działa po restarcie Pi. Sterowanie automatyczne: usunąć dwie linie `fan_temp` z `/boot/firmware/config.txt`.
- Zaliczone zadania i czasy grup: `/var/lib/gestmq-lab/scores.json`. Zostają po restarcie usługi i Pi, zeruje je przycisk na `lab.html`.
- Ustawienia: `/etc/gestmq/gestmq.env` (kamera, rozdzielczość, progi gestów). Kolejne deploye nie nadpisują tego pliku. Po zmianie: `sudo systemctl restart gestmq.target`.
- Sieć `GestMQ`: profil NetworkManagera `gestmq-ap` (2,4 GHz, WPA2, Pi = 10.42.0.1 z DHCP). Ręczne włączenie: `sudo nmcli connection up gestmq-ap` (zrywa sesję SSH przez Wi-Fi).

## systemd

| Unit | Rola |
| --- | --- |
| `gestmq.target` | cały stos, włączany przy starcie systemu |
| `gestmq-detector.service` | kamera i rozpoznawanie gestów, restart 2 s po awarii |
| `gestmq-mapper.service` | gest na komendę, potwierdzenia, opóźnienia |
| `gestmq-lab.service` | serwer laba: zgłoszenia grup, sejf, wyścig |
| `gestmq-led.service` | diody grup na GPIO |
| `gestmq-dashboard.service` | strona na porcie 8080, także zestaw dla studentów (`/kit/`) |
| `mosquitto.service` | broker: 1883 (MQTT), 9001 (WebSocket), konfiguracja w `/etc/mosquitto/conf.d/gestmq.conf` |
| `gestmq-wifi-fallback.timer` | 45 s po starcie włącza AP, jeśli Pi nie połączyło się ze znanym Wi-Fi |

```bash
systemctl status gestmq.target gestmq-detector gestmq-mapper gestmq-lab gestmq-led gestmq-dashboard mosquitto
sudo systemctl restart gestmq.target          # cały stos
sudo systemctl stop gestmq-detector           # jedna usługa
journalctl -u gestmq-detector -f              # logi na żywo
journalctl -u gestmq-mapper --since "10 min ago"
systemctl list-timers gestmq-wifi-fallback.timer
sudo systemctl edit gestmq-detector           # nadpisanie ustawień unitu
```

Z laptopa to samo przez `make status` i `make logs`.
