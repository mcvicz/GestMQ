# Protokół: co dokładnie idzie przez MQTT

Opis stanu z 24.12.2026, wersja schematu 1. Przykłady to wiadomości zapisane w próbie na Raspberry Pi 5, skrócone tam, gdzie jest wielokropek. Dłoń była w tej próbie z nagrania, a gest wysłany ręcznie, dlatego nadawcą jest w nich `replay` i `make` zamiast `detector`. Lista topiców w jednej tabeli jest w [README](../README.md#protokół-w-skrócie), stałe w kodzie w `gestmq/protocol.py`.

## Broker i połączenia

| | Wartość |
| --- | --- |
| Broker | Mosquitto na Raspberry Pi, MQTT 5.0 |
| Porty | 1883 (MQTT po TCP: usługi, laptop, programy grup), 9001 (MQTT przez WebSocket: strony w przeglądarce) |
| Logowanie i szyfrowanie | brak, bo sieć jest zamknięta i zaufana. Skutek: każdy może publikować za każdego i czytać cudze PIN-y. |
| Client ID | usługi mają stałe: `gestmq-detector`, `gestmq-mapper`, `gestmq-lab`, `gestmq-led`, `gestmq-laptop`. Program grupy ma `gestlab-<grupa>-<losowe>`. |
| Keepalive | 10 s. Broker uznaje klienta za utraconego po 1,5 × keepalive, czyli po około 15 s ciszy. |
| Ponowne łączenie | usługi próbują same, z odstępem od 1 do 30 s, i odnawiają subskrypcje |

**Status i Last Will.** Każda usługa i każda grupa po połączeniu publikuje `online` na `gestmq/<kto>/status` (QoS 1, retained). Przy łączeniu zostawia u brokera testament: `offline` na ten sam topic, też retained.

- Zwykłe wyjście (Ctrl+C): program sam wysyła `offline`.
- Zabity proces: system zamyka połączenie TCP i broker od razu publikuje testament.
- Zerwana sieć: testament po około 15 s.

**Sesja laptopa.** Tylko klient laptopa ma trwałą sesję (Session Expiry 60 s). Jeśli na chwilę zniknie, broker przechowa dla niego wiadomości QoS 1. Polecenia mają termin ważności 5 s, więc po powrocie dostanie tylko świeże.

## Wspólna koperta

Każda wiadomość pod `gestmq/` to JSON w UTF-8, oprócz statusu, który jest zwykłym tekstem.

| Pole | Znaczenie |
| --- | --- |
| `v` | wersja schematu, teraz 1. Wiadomość z inną wersją jest odrzucana. |
| `ts` | zegar nadawcy, milisekundy od 1970. Tylko do podglądu: bez internetu zegary się rozjeżdżają. |
| `src` | nadawca |
| `run`, `seq` | losowy identyfikator uruchomienia i licznik. Razem ze `src` jednoznacznie nazywają zdarzenie. |
| `id` | identyfikator polecenia albo zgłoszenia; odpowiedź go powtarza |
| `mono_ns` | chwila zrobienia klatki na zegarze monotonicznym Pi. Z tego, a nie z `ts`, liczymy opóźnienia. |

## Wiadomości

### Strumień dłoni: `gestmq/detector/hand`

QoS 0, bez retained. Z dłonią do 15 wiadomości na sekundę (z kamerą USB 8–10, bo tyle daje klatek), bez dłoni jedna na sekundę.

```json
{"v":1,"ts":1798151991448,"src":"replay","run":"replay-616828","frame":1,"mono_ns":43447229855748,
 "w":320,"h":240,"hand":"Left","gesture":"Closed_Fist","score":0.64,
 "lm":[[0.6822,0.8778,-0.0],[0.6243,0.8216,-0.017], …]}
```

`lm` to 21 punktów: x i y jako ułamek szerokości i wysokości obrazu, z to głębokość względem nadgarstka. Obraz jest odbity jak w lustrze, a y rośnie w dół. Bez dłoni `hand`, `gesture` i `lm` mają wartość `null`. Para `run` i `frame` nazywa klatkę: na nią powołują się grupy.

QoS 0, bo zgubioną klatkę za chwilę zastąpi następna.

### Gest: `gestmq/detector/gesture`

QoS 1. Jedna wiadomość na jeden pokazany gest, a nie na klatkę: gest musi się utrzymać przez 5 klatek z rzędu, a otwarta dłoń dodatkowo przez chwilę nieruchomo, żeby nie mylić jej z początkiem przesunięcia.

```json
{"v":1,"ts":1798151993583,"src":"make","run":"doc10361","seq":1,"gesture":"Swipe_Left",
 "hand":"Right","score":0.55,"rule":"swipe"}
```

Detektor dopisuje jeszcze `mono_ns`.

Nazwy z MediaPipe: `Thumb_Up`, `Thumb_Down`, `Victory`, `Pointing_Up`, `Open_Palm`, `Closed_Fist`, `ILoveYou`. Dwa gesty rozpoznaje nasza własna reguła na 21 punktach: `Swipe_Left` i `Swipe_Right`, czyli otwarta dłoń przesunięta w bok, z punktu widzenia osoby przed kamerą. Pole `rule` mówi, że gest pochodzi z reguły (`swipe` albo `thumb`), a nie z MediaPipe.

### Polecenie i potwierdzenie: `gestmq/<urządzenie>/cmd`, `…/ack`

QoS 1. Mapper zamienia gest na polecenie zależnie od trybu.

```json
{"v":1,"ts":1798151993527,"src":"mapper","id":"41f58d-10","action":"next_slide",
 "gesture":"Swipe_Left","cause":"doc10361-1"}
{"v":1,"ts":1798151993611,"src":"laptop","id":"41f58d-10","ok":true}
```

Właściwości MQTT 5 w poleceniu: Message Expiry 5 s, Response Topic `gestmq/laptop/ack`, Correlation Data równe `id`.

| Tryb | Gest | Polecenie |
| --- | --- | --- |
| Slajdy | `Swipe_Left`, zapas `Thumb_Up` | następny slajd |
| | `Swipe_Right`, zapas `Thumb_Down` | poprzedni slajd |
| | `Open_Palm` / `Closed_Fist` | diody: przełącz / zgaś |
| Media | `Swipe_Left`, zapas `Thumb_Up` | głośniej |
| | `Swipe_Right`, zapas `Thumb_Down` | ciszej |
| | `Open_Palm` | odtwarzaj / pauza |
| | `Closed_Fist` | diody: zgaś |
| Lab | żaden | gesty liczą się tylko grupom |

`ILoveYou` przełącza między trybami Slajdy i Media. Tryb Lab włącza się i wyłącza tylko na stronie. Aktualny tryb jest na `gestmq/mapper/mode` (retained).

### Diody: `gestmq/led/cmd`

```json
{"v":1,"ts":1798151991623,"src":"lab","id":"lab-ed0459-22","action":"blink","times":3,"led":1,"part":0}
```

`action`: `on`, `off`, `toggle` albo `blink`. `led` to numer pary diod grupy (0–3), a bez niego polecenie dotyczy wszystkich. `part` wybiera jedną diodę z pary. To jedyny topic, na który piszą i serwer, i grupy.

### Zgłoszenie i odpowiedź: `gestmq/<grupa>/claim`, `…/result`

QoS 1. Grupa pisze: „w tej klatce widzę nasz gest”. Serwer bierze swoją kopię tej samej klatki i sprawdza.

```json
{"v":1,"ts":1798152000094,"src":"g2","run":"dd380d","seq":4,"id":"g2-dd380d-4","task":"fingers",
 "count":2,"frame_run":"replay-441fd8","frame":43,"show":{"text":"Cześć!","emoji":"👋","color":"orange"}}
{"v":1,"ts":1798152000017,"src":"lab","id":"g2-dd380d-4","group":"g2","task":"fingers","ok":true,
 "reason":"zaliczone","first":true,"done":3,"latency_ms":7.7,"show":{…}}
```

| Pole odpowiedzi | Znaczenie |
| --- | --- |
| `ok`, `reason` | czy się zgadza; gdy nie, co zobaczył serwer („serwer policzył 4 palce bez kciuka …”) |
| `first` | ta odpowiedź zaliczyła zadanie po raz pierwszy |
| `done` | ile z czterech zadań grupa ma zaliczonych |
| `latency_ms` | od zrobienia klatki do sprawdzenia zgłoszenia, na zegarze Pi |

Zgłoszenie niesie Response Topic i Correlation Data. Po połączeniu program wysyła `task: "hello"` i w odpowiedzi dostaje swój gest i swoją liczbę. Zadanie 1 nie ma zgłoszenia: serwer i sterownik diod dostają to samo polecenie z `gestmq/led/cmd`.

### PIN: `gestmq/<grupa>/pin`

QoS 1. Ten sam topic działa w sejfie i w wyścigu.

```json
{"v":1,"ts":1798152002169,"src":"g2","run":"dd380d","seq":5,"id":"g2-dd380d-5","pin":[1,4,2,3],"show":{…}}
```

PIN wysłany z QoS 0 serwer odrzuca i wyjaśnia dlaczego: to część zadania 4. Odpowiedź przychodzi na `gestmq/<grupa>/result`.

### Sejf i wyścig: `gestmq/lab/safe`

QoS 1, retained. W danej chwili działa jedno albo drugie.

```json
{…,"src":"lab","mode":"safe","on":true,"round":1,"length":4,"read":4,"pin":[4,2,4,3],
 "opened":[{"group":"g3","ms":42},{"group":"g2","ms":42},{"group":"g1","ms":43},{"group":"g4","ms":43}]}
{"v":1,"ts":1798152002127,"src":"lab","mode":"race","on":false,"phase":"done","group":"g2","round":3,"length":4,
 "read":4,"wrong":0,"pin":[1,4,2,3],"ms":5556,"best":true,"ready_s":3,"limit_s":45}
```

- **Cyfra** to ta sama liczba palców (1–4, bez kciuka) utrzymana przez 0,8 s. Serwer i programy grup liczą to tym samym kodem z tych samych klatek.
- **Sejf:** `read` mówi, ile cyfr odczytano, `pin` pojawia się dopiero po czwartej, `opened` to grupy, które otworzyły, i czas od ostatniej cyfry. Nowa runda po 6 s, a PIN porzucony w połowie kasuje się po 20 s.
- **Wyścig:** `phase` to `ready` (odliczanie, sekwencja jeszcze ukryta), `go`, `done` albo `late` (po 45 s). `ms` to czas od pokazania sekwencji do przyjęcia PIN-u.

### Stan laba: `gestmq/lab/info`, `gestmq/lab/scores`

QoS 1, retained. `info` niesie adresy serwera, zadania grup i listę nagrań. `scores` to dla każdej grupy zaliczone zadania, najlepszy czas i liczba prób:

```json
{"scores":{"g2":{"ok":4,"wrong":0,"done":{"led":true,"builtin":true,"fingers":true,"thumb":false,"safe":true},
 "best_ms":5556,"tries":1}, …}}
```

### Sterowanie ze strony: `gestmq/lab/control`, `gestmq/mapper/control`

QoS 1.

| Wiadomość | Skutek |
| --- | --- |
| `{"action":"reset"}` | zeruje tablicę |
| `{"action":"safe","on":true}` | włącza albo wyłącza sejf |
| `{"action":"race","on":true}`, `{"action":"race","group":"g2"}` | otwiera wyścig, zaczyna próbę grupy |
| `{"action":"replay","sample":"Victory"}` | odtwarza nagraną dłoń; `"PIN"` pokazuje cztery cyfry |
| `{"mode":"media"}` na `mapper/control` | zmienia tryb |

### Telemetria i podgląd

`gestmq/detector/telemetry` (co 5 s: kamera, klatki na sekundę, czas rozpoznania, temperatura) i `gestmq/mapper/telemetry` (czas każdego polecenia) idą z QoS 0. Mały obraz z kamery ma osobny topic `camera/view` poza `gestmq/`, żeby grupy słuchające `gestmq/#` dostawały sam JSON. Detektor wysyła go tylko wtedy, gdy strona o niego prosi na `camera/viewer`. Raporty komputerów z `sprawdz.bat` czekają na `gestmq/preflight/<komputer>` (retained), czyta je `make sala`.

## Przebieg: slajd

```mermaid
sequenceDiagram
    participant D as Detektor
    participant B as Broker
    participant M as Mapper
    participant L as Laptop
    D->>B: detector/gesture Swipe_Left (QoS 1)
    B->>M: detector/gesture
    M->>B: laptop/cmd next_slide (QoS 1, ważne 5 s)
    B->>L: laptop/cmd
    Note over L: naciska strzałkę
    L->>B: laptop/ack ok (QoS 1)
    B->>M: laptop/ack
    M->>B: mapper/telemetry czas polecenia (QoS 0)
```

## Przebieg: zadania 2 i 3

```mermaid
sequenceDiagram
    participant D as Detektor
    participant B as Broker
    participant G as Program grupy
    participant S as Serwer laba
    D->>B: detector/hand, klatka 43 (QoS 0)
    B->>G: klatka 43
    B->>S: klatka 43 (kopia w pamięci)
    Note over G: warunek z main.py prawdziwy w 3 klatkach z rzędu
    G->>B: g2/claim „klatka 43, 2 palce” (QoS 1)
    B->>S: g2/claim
    Note over S: liczy palce na swojej kopii klatki
    S->>B: g2/result OK (QoS 1)
    B->>G: g2/result
    S->>B: lab/scores (retained), led/cmd
```

## Co się dzieje, gdy…

| Sytuacja | Reakcja |
| --- | --- |
| Wiadomość QoS 1 przyszła dwa razy | Odbiorca poznaje ją po `src`, `run` i `seq` (polecenie po `id`). Serwer odpowiada drugi raz tak samo i nic nie zalicza podwójnie. Dlatego nie potrzebujemy QoS 2. |
| Zginęła klatka dłoni | Nic: za chwilę jest następna. Jeśli grupa powoła się na klatkę, której serwer nie ma, dostanie prośbę o powtórkę i nie liczy się to jako błąd. |
| Polecenie czekało ponad 5 s | Broker je wyrzuca (Message Expiry). |
| Laptop nie potwierdził polecenia | Mapper zapomina o nim po 10 s. Nie powtarza: spóźniony slajd jest gorszy niż brak slajdu. |
| Restart serwera laba albo Pi | Zaliczone zadania i czasy są w pliku na karcie SD i wracają same. |
| Wiadomość nie jest JSON-em v1 | Usługa zapisuje to w logu i idzie dalej. |

## Zmierzone

Raspberry Pi 5, kamera USB 320×240, laptop i programy grup przez domowe Wi-Fi, 24.12.2026. To pojedyncze próby, a nie statystyka.

| Co | Wynik |
| --- | --- |
| Polecenie do laptopa i potwierdzenie z powrotem, bez naciskania klawisza | 7 i 11 ms |
| Od klatki do sprawdzenia zgłoszenia na serwerze (dłoń z nagrania) | 8–43 ms |
| Od wysłania zgłoszenia do odpowiedzi w programie grupy | 9–64 ms |
| Klatka z dłonią / bez dłoni | około 670 B / 160 B |
| Rozpoznanie klatki na żywo, bez dłoni w kadrze | 31–41 ms, a z procesorem na stałe na pełnym zegarze 31 ms |
| Klatki na sekundę przy słabym świetle | około 8, ogranicza je kamera |
| Zabity detektor: `offline` / z powrotem `online` | od razu / po około 3 s |

Czasy rozpoznania na zdjęciach 640×480, dla Pi 5 i Pi 4, są w [README](../README.md#raspberry-pi-4-i-pi-5).

## Podsłuch

```bash
mosquitto_sub -h <adres Pi> -v -t 'gestmq/#'                # cały ruch oprócz obrazu
mosquitto_sub -h <adres Pi> -v -t 'gestmq/+/status'         # kto jest online
mosquitto_sub -h <adres Pi> -t gestmq/detector/hand -C 1    # jedna klatka
```

Studenci mają to samo w `podglad.bat`.
