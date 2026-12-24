# Plan przeprowadzenia zajęć

Stan na 24.12.2026. Data zajęć nie jest jeszcze ustalona, więc terminy liczymy wstecz od niej.

Ten dokument mówi, co i kiedy się dzieje. Szczegóły są w dwóch innych: [06](06-proba-w-sali.md) opisuje wizytę w sali i awarie na komputerach, [07](07-prowadzenie-labu.md) prowadzi przez lab krok po kroku.

## Zasady

- **Na zajęciach nic nie dzieje się pierwszy raz.** Każdy krok przechodzimy wcześniej na tym samym sprzęcie i w tej samej sieci.
- **Jedna konfiguracja.** Pi jest serwerem w sieci sali. Laptop łączy się z Wi-Fi `GestMQ`, które wystawia Pi, i tylko wyświetla. Komputery grup mają gotowy zestaw z własnym Pythonem, adresem serwera i numerem grupy.
- **Etapy z warunkiem przejścia.** Następny etap zaczyna się dopiero, gdy poprzedni przeszedł w całości.
- **Plan B dla każdej części.** Kamerę zastępują nagrane dłonie, Pi zastępuje laptop, a kartę SD jej kopia.

## Etapy przygotowań

| Etap | Kiedy | Przechodzimy dalej, gdy |
| --- | --- | --- |
| 1. Pi, kamera, diody | teraz | `make deploy` przechodzi, kamera widzi dłoń, każdy gest i sejf sprawdzone prawdziwą ręką |
| 2. Zestaw na Windowsie | po etapie 1 | cała lista „Test na Windowsie” przeszła na komputerze bez Pythona |
| 3. Wizyta w sali | co najmniej tydzień przed zajęciami | każdy komputer ma READY w `make sala`, Pi ma stały adres |
| 4. Próba generalna | 2–3 dni przed | wykład, demo i lab mieszczą się w 90 minutach, plan B przećwiczony, zapasowa karta SD gotowa |
| 5. Zajęcia | data do ustalenia | |

Największe ryzyko to sieć sali. Dlatego wizyta jest co najmniej tydzień wcześniej: zostaje czas na rozmowę z administratorem.

### Co już działa, a czego jeszcze nie sprawdziliśmy

Sprawdzone na Raspberry Pi 5 z kamerą USB i modułem 8 diod:

- cztery grupy naraz, wszystkie zadania, sejf i wyścig **na nagranych dłoniach**;
- otwarta dłoń, V, palec wskazujący i liczby palców prawdziwą ręką przed kamerą, w słabym świetle;
- slajdy i głośność z klienta laptopa, z wygasaniem spóźnionych poleceń;
- powrót detektora po awarii: `offline` od razu, `online` po około 3 sekundach.

Do sprawdzenia:

- [ ] przesunięcie dłoni w lewo i w prawo (slajdy) prawdziwą ręką;
- [ ] pięść trzymana przed kamerą (gest grupy g2);
- [ ] PIN do sejfu i jeden wyścig pokazane palcami;
- [ ] zestaw na prawdziwym komputerze z Windowsem;
- [ ] Wi-Fi `GestMQ` na Pi 5: czy laptop się łączy i czy sieć włącza się sama po starcie;
- [ ] kopia karty SD;
- [ ] próba generalna z zegarkiem.

## Test na Windowsie

Komputer albo maszyna wirtualna bez Pythona, w tej samej sieci co Pi. Na Macu z M4 działa UTM z Windows 11 ARM w trybie sieci mostkowej (bridged). Bez Pi serwerem może być laptop: `make server-local`.

- [ ] Przeglądarka otwiera `http://<adres Pi>:8080/kit/` i pokazuje 4 grupy.
- [ ] Komenda PowerShell grupy g1 tworzy na pulpicie folder `gestlab`, a `main.py` ma w nim grupę g1 i adres serwera.
- [ ] Ten sam zestaw pobrany przeglądarką i rozpakowany przez „Wyodrębnij wszystkie”. Zapisujemy, jakie ostrzeżenia pokazuje Windows przy `.bat`.
- [ ] `sprawdz.bat` kończy się bez błędów, a `make sala` na laptopie pokazuje READY.
- [ ] `test.bat` w pustym zestawie wskazuje linie z `___`. Po wpisaniu rozwiązań przy każdym zadaniu jest DOBRZE.
- [ ] `uruchom.bat`: kafelek g1 na `lab.html` jest online, zadania zaliczają się przed kamerą.
- [ ] `przyklad.bat` pokazuje dwie odległości dla palca, `podglad.bat` pokazuje wiadomości.
- [ ] Ctrl+C: kafelek od razu offline. Zamknięcie okna krzyżykiem: zapisujemy, po ilu sekundach (odpowiedź na pytanie o Last Will).
- [ ] Polskie znaki i emoji w konsoli są czytelne.
- [ ] Cztery okna naraz (g1–g4): zadania zaliczają się osobno, nic się nie rozłącza.

## Dzień zajęć minuta po minucie

Jesteśmy w sali 30 minut przed startem. Dalej idziemy dopiero, gdy zgadza się ostatnia kolumna.

| Minuta | Co | Kto | Sprawdzenie |
| --- | --- | --- | --- |
| −30 | Pi prosto do gniazdka i kablem do sieci sali, kamera na miejscu, światło z przodu. Laptop do Wi-Fi `GestMQ` i do projektora. | Paweł | `lab.html`: usługi online, kamera widzi dłoń, co najmniej 11 fps, bez „za ciemno” |
| −20 | Folder `gestlab` na każdym pulpicie, `sprawdz.bat` uruchomiony. Kartki na biurkach. | Kuba | `make sala BROKER=10.42.0.1`: wszędzie READY |
| −15 | `make pokaz BROKER=10.42.0.1`, żeby `main.py` do pokazu był pusty. | Paweł | `make pokaz-test` pisze „do zrobienia” |
| −10 | **Gesty sterują: Slajdy**, slajdy z PDF na pełnym ekranie, `make laptop BROKER=10.42.0.1`. | Sara | dłoń przesunięta w lewo przełącza slajd |
| 0–30 | Wykład: MQTT, potem GestMQ ([09](09-scenariusz-wykladu.md)). | Sara, Kuba | |
| 30–40 | Demo na żywo (niżej). | Paweł, Sara przy kamerze | wszystko widać na projektorze |
| 40–82 | Lab, zadania 1–4 ([07](07-prowadzenie-labu.md)). | Paweł pokazuje, Kuba i Paweł chodzą po sali, Sara przy kamerze | każda grupa ma „4 z 4” |
| 82–87 | Finał: wyścig. | Paweł, jedna osoba z każdej grupy | czas na każdym kafelku |
| 87–90 | Wyniki i dwa pytania. | Paweł | koniec o czasie |

Tekst wykładu to około 23 minuty samego mówienia, więc zostaje kilka minut na pytania. Jeśli wykład się przeciągnie, skracamy demo do kroków 1, 2 i 5.

## Demo krok po kroku

Przygotowane wcześniej: terminal z `make laptop BROKER=10.42.0.1`, drugi terminal zalogowany na Pi (`ssh gestmq`), `lab.html` i widok techniczny (`http://10.42.0.1:8080`) w osobnych kartach, muzyka gotowa do włączenia. Sara stoi przy kamerze.

1. **Termin ważności polecenia.** Na ekranie slajdy.
   - Ctrl+C w terminalu klienta. Sara przesuwa dłoń w lewo. Od razu strzałka w górę i Enter, żeby uruchomić klienta jeszcze raz: slajd przeskakuje. Broker przechował polecenie w sesji laptopa.
   - Jeszcze raz Ctrl+C i dłoń w lewo, ale teraz czekamy 10 sekund. Po uruchomieniu slajd stoi: po 5 sekundach broker wyrzucił polecenie.
2. **Wskaźnik.** `lab.html`. Sara rysuje w powietrzu palcem wskazującym, na projektorze zostaje ślad. To nie obraz z kamery, tylko 21 punktów przez MQTT.
3. **Perfect.** Kciuk zbliżany do palca wskazującego przesuwa pasek.
4. **Media.** Przycisk **Media**, muzyka gra. Otwarta dłoń trzymana nieruchomo to pauza, przesunięcie w lewo pogłaśnia, w prawo ścisza. Ten sam gest co przy slajdach, inne znaczenie: decyduje mapper. Na koniec Victory, czyli konfetti.
5. **Awaria.** Widok techniczny. Na Pi:
   ```bash
   sudo systemctl kill -s KILL gestmq-detector
   ```
   Detektor nie zdążył się pożegnać, więc `offline` publikuje za niego broker (Last Will), od razu. Systemd uruchamia go po 2 sekundach, status wraca po około trzech.
6. Przed labem **Gesty sterują: Lab** i **Narzędzia → Wyzeruj tablicę**.

Wskazówki do przesuwania dłoni: najpierw pokazać otwartą dłoń i chwilę ją zatrzymać, potem przesunąć ją w bok jednym spokojnym ruchem. Droga powrotna się nie liczy. Zapasem jest kciuk w górę i strzałki na klawiaturze.

## Plan B

| Co pada | Jak poznać | Reakcja |
| --- | --- | --- |
| Kamera | `lab.html`: „brak kamery” albo dłoń ciągle znika | **Narzędzia → Odtwórz nagraną dłoń**. Do sejfu i wyścigu **Cyfry do sejfu albo wyścigu**. |
| System na Pi | wszystko offline, brak Wi-Fi `GestMQ` | zapasowa karta SD |
| Pi | nie startuje także z drugą kartą | laptop jako serwer (`make server-local`), kablem do sieci sali; grupy pobierają zestaw z jego adresu |
| Pi ma inny adres niż na wizycie | grupy: „Nie mogę połączyć się z …” | nowy adres jest w nagłówku `lab.html`; grupy poprawiają `SERVER` w `main.py` |
| Laptop nie widzi Wi-Fi `GestMQ` | brak sieci na liście | laptop kablem do sieci sali, `lab.html` z adresu Pi w tej sieci |
| Komputer grupy | nie startuje albo nie ma sieci | grupa dołącza do sąsiedniej albo pracuje na naszym laptopie |
| Gesty nie przełączają slajdów | slajd stoi | strzałki na klawiaturze; potem sprawdzić tryb **Slajdy** i uprawnienie Dostępność dla terminala |
| Grupa utknęła | kilka minut bez postępu | rozwiązanie z [07](07-prowadzenie-labu.md) na projektor |
| Brakuje czasu | po 82. minucie sejf nieskończony | jedna runda wyścigu albo sam sejf |

## Co zabrać

- [ ] Raspberry Pi 5 z zasilaczem 27 W i kamerą USB
- [ ] moduł 8 diod (BTE18-09A) z przewodami; które wyjście na który pin, jest w [README](../README.md)
- [ ] uchwyt albo statyw do kamery, lampka do doświetlenia dłoni z przodu
- [ ] zapasowa karta SD z kopią systemu
- [ ] Raspberry Pi 4 z zasilaczem 15 W jako zapas, jeśli do tego czasu działa
- [ ] dwa kable Ethernet, 3 m
- [ ] laptop z zasilaczem, przejściówki USB-C na HDMI i na Ethernet
- [ ] pendrive: `gestlab-windows.zip` (`make kit`), slajdy i kartka dla grup w PDF
- [ ] kartki dla grup (`03`, strony 1–2, druk dwustronny), po jednej na grupę i dwie zapasowe
- [ ] wydrukowany scenariusz ([09](09-scenariusz-wykladu.md)) dla Sary i Kuby oraz [07](07-prowadzenie-labu.md) dla Pawła

Zasilacz Pi wpinamy prosto do gniazdka, bez listwy.

## Do ustalenia

Najpilniejsza jest data, bo od niej zależy reszta. Jeśli nikt nie zdecyduje inaczej, robimy tak, jak w ostatniej kolumnie.

| Sprawa | Kto decyduje | Propozycja |
| --- | --- | --- |
| Data zajęć i wizyty w sali | prowadzący | wizyta co najmniej tydzień przed, próba 2–3 dni przed |
| Stały adres dla Pi | administrator | rezerwacja DHCP po adresie MAC |
| Czy komputery czyszczą się po restarcie | administrator | jeśli tak, zestawy pobieramy 20 minut przed zajęciami |
| Liczba komputerów i grup | prowadzący | 4 grupy (g1–g4) |
| Pytania kontrolne: oddawane czy omawiane | prowadzący | omawiane na głos na końcu, bez sprawozdania |

Ustalone: na komputerach niczego nie instalujemy. Gesty grup: g1 `Open_Palm` i 1 palec, g2 `Closed_Fist` i 2, g3 `Victory` i 3, g4 `Pointing_Up` i 4. Diody i kamera USB są od prowadzącego.
