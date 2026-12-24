# Prowadzenie labu krok po kroku (50 minut)

Dla prowadzących. Grupa zna Pythona słabo albo wcale, więc każde zadanie idzie tym samym rytmem:

1. **Paweł pokazuje** na projektorze to samo zadanie na swoim programie (grupa `g0`, gest Thumb_Up): co wpisać, `test`, `uruchom`, efekt.
2. **Grupy robią** to u siebie, ze swoim gestem i swoją liczbą. Kuba i Paweł chodzą po sali, Sara stoi przy kamerze.
3. **Wszyscy mają** „DOBRZE” przy tym zadaniu w `test.bat`, dopiero wtedy następne. Gdy czas minął, Paweł zostawia rozwiązanie na ekranie i grupy je przepisują. Nikt nie zostaje z tyłu.

Studenci piszą tylko w `main.py`, tylko między liniami TODO, w miejscach `___`. Razem to 10 krótkich wpisów.

## Przygotowanie (przed zajęciami)

- Pi, kamera i diody działają, `lab.html` na projektorze, w sali jest jasno: przy kamerze pokazuje się co najmniej 11 fps, bez „za ciemno”.
- Na każdym komputerze folder `gestlab` tej grupy na pulpicie i wydrukowana kartka (`docs/03-instrukcja-laboratoryjna.pdf`, strony 1–2, druk dwustronny).
- Na laptopie Pawła: `make pokaz BROKER=<adres Pi>`. Pobiera czysty zestaw `g0` i otwiera `main.py`. Dalej w terminalu:

| Komenda | To samo co u studentów |
| --- | --- |
| `make pokaz-test` | `test.bat` |
| `make pokaz-start` (Ctrl+C) | `uruchom.bat` |
| `make pokaz-przyklad` (Ctrl+C) | `przyklad.bat` |

- Edytor i terminal obok siebie, czcionka powiększona (Cmd +), tak żeby było widać z ostatniego rzędu.
- Próba przed zajęciami robi swoje wpisy w `main.py`, więc tuż przed labem jeszcze raz `make pokaz`: zaczyna od pustego pliku.

## Plan

| Minuta | Co |
| --- | --- |
| 40–50 | Zadanie 1: diody (razem ze znalezieniem folderu i Notatnika) |
| 50–58 | Zadanie 2: gest |
| 58–73 | Zadanie 3: palce |
| 73–82 | Zadanie 4: sejf |
| 82–87 | Finał: wyścig na sekwencję |
| 87–90 | Pytania i wyniki |

Punktów nie ma. Na kafelku widać, ile z czterech zadań grupa zaliczyła, a po wyścigu jej najlepszy czas. Podczas zadań nikt się nie ściga: chodzi o to, żeby wszystkie grupy miały komplet. Bonus (kciuk) robią tylko grupy, które się nudzą.

## Minuta 40: start

Na `lab.html`: **Gesty sterują: Lab** (gesty nie ruszają już slajdów), **Narzędzia → Wyzeruj tablicę**.

Paweł: „Macie na pulpicie folder gestlab i kartkę. Piszecie w jednym pliku, main.py, tylko w miejscach z trzema kreskami. Po każdej zmianie robicie trzy rzeczy: Ctrl+S, test.bat, uruchom.bat.”

## Zadanie 1: diody (10 min)

**Pokaz (3 min).** Otwórz `main.py`, przewiń do TODO 0 i zmień podpis. W TODO 1 wpisz i mów na głos, co to jest:

```python
lab.publish("gestmq/led/cmd", {"action": "blink", "led": lab.led})
```

„Pierwsze to topic, czyli adres, na którym diody czekają. Drugie to polecenie: mrugnij.” Potem zapis, `make pokaz-test`, `make pokaz-start`. U Pawła mrugają wszystkie diody naraz, u grup tylko ich dwie.

**Grupy.** To samo u siebie. Tu wpis jest identyczny dla wszystkich, chodzi o opanowanie rytmu: zapis, test, uruchomienie.

**Dalej, gdy** każda grupa ma podpis na kafelku i zaznaczone „diody”.

**Typowe kłopoty:** plik niezapisany (Ctrl+S), stare okno programu wciąż otwarte, skasowany cudzysłów, literówka w topicu (program po 3 sekundach pisze, że serwer nie odpowiedział).

## Zadanie 2: gest (8 min)

**Pokaz (2 min).** „MediaPipe sam nazywa gest. My pytamy, czy to nasz.” TODO 2:

```python
return hand.gesture == "Thumb_Up"
```

„Dwa znaki równości to pytanie, a nie przypisanie.” Zapis, test, uruchomienie, Sara pokazuje kciuk w górę: `[OK] zadanie 2`.

**Grupy.** Wpisują swój gest z kartki. Sara pokazuje po kolei: otwarta dłoń, pięść, V, palec wskazujący, i powtarza kolejkę, aż każda grupa ma zaliczone.

| Grupa | Wpis |
| --- | --- |
| g1 | `"Open_Palm"` |
| g2 | `"Closed_Fist"` |
| g3 | `"Victory"` |
| g4 | `"Pointing_Up"` |

**Typowe kłopoty:** mała litera, spacja zamiast podkreślnika, brak cudzysłowu (program podpowiada to po polsku).

## Zadanie 3: palce (15 min)

**Pokaz (4 min).** Najpierw `make pokaz-przyklad`, Sara prostuje i zgina palec wskazujący. Na ekranie dwie liczby: czubek i staw. „Kiedy palec jest prosty, czubek jest dalej od nadgarstka niż staw. To cały pomysł.” Pokaż na kartce punkty 0, 6 i 8.

Potem TODO 3 w `main.py`, ale **bez wpisywania**: „`tip` to czubek, `pip` to staw. Pętla robi to samo dla czterech palców. Co wstawić, wiecie z przykładu.”

**Grupy (8 min).** `przyklad.bat`, potem trzy wpisy, `test.bat`, `uruchom.bat`. Sara pokazuje po kolei 1, 2, 3 i 4 palce, kciuk schowany.

**W minucie 70** Paweł wpisuje rozwiązanie na projektorze, a kto nie ma, przepisuje:

```python
if hand.distance(0, tip) > hand.distance(0, pip):
    licznik = licznik + 1
```

Bez działającego zadania 3 nie ma sejfu, więc tu czekamy na wszystkich.

**Typowe kłopoty:** zamienione `tip` i `pip` (test pokazuje tabelę z „ŹLE”), skasowane wcięcie.

## Zadanie 4: sejf (9 min)

**Pokaz (3 min).** „Kamera widzi PIN pokazywany palcami. Wasze liczenie zamienia palce na cyfry. Zostało wysłać PIN, gdy są wszystkie cztery.” Paweł omawia cztery puste miejsca, ale zostawia je grupom: ile cyfr, czyj topic, co wysyłamy, jaki QoS. Pytanie do sali: „PIN nie może zginąć. QoS 0 czy 1?”

Rozwiązanie (dla g3):

```python
if len(cyfry) == 4:
    lab.publish("gestmq/g3/pin", {"pin": cyfry}, qos=1)
```

**Grupy (5 min).** Cztery wpisy, `test.bat`, `uruchom.bat`. W tym czasie na `lab.html` przycisk **Uruchom sejf**.

**Sara przy kamerze:**
- cztery cyfry od 1 do 4, kciuk schowany, np. 3, 1, 4, 2;
- każdą trzyma około sekundy, aż w okienku na projektorze pojawi się ✓;
- dwie cyfry obok siebie muszą być różne (3, 3 liczy się jako jedna trójka);
- po czwartej cyfrze projektor pokazuje PIN i grupy, które otworzyły. Po 6 sekundach sama zaczyna się nowa runda.

PIN wymyśla Sara. Serwer czyta go z tych samych klatek co grupy, więc nawet jeśli kamera przeczyta coś innego, niż Sara miała na myśli, wszyscy widzą to samo i sejf się otworzy.

**Typowe kłopoty:** `qos=0` (serwer odsyła wyjaśnienie), numer grupy bez `g`, `"cyfry"` w cudzysłowie. Program uruchomiony w połowie rundy czeka na następną: to normalne.

## Finał: wyścig (5 min)

Każda grupa ma uruchomiony program z zadania 4. Nikt nic nie dopisuje. Na `lab.html` przycisk **Wyścig**.

1. Grupa wysyła jedną osobę do kamery. Paweł klika nazwę grupy.
2. Projektor odlicza 3, 2, 1, potem pokazuje cztery cyfry i rusza zegar.
3. Osoba pokazuje je palcami po kolei, kciuk schowany. Biała ramka pokazuje, która cyfra jest teraz. Gdy przejdzie na następną, można zmieniać palce.
4. Po czwartej cyfrze program grupy wysyła sekwencję i zegar staje. Czas zostaje na kafelku.

Jedna próba to około 10 sekund i chwila na zmianę osoby, więc runda czterech grup zajmuje 2–3 minuty. Jeśli starczy czasu, druga runda: liczy się lepszy wynik. Najszybsza grupa ma na kafelku „najszybsi”.

Paweł: „Pomyłka nie przerywa próby, tylko kosztuje sekundy. Szybciej nie znaczy lepiej: każdą cyfrę trzeba przytrzymać prawie sekundę, inaczej kamera jej nie zaliczy.”

- Pomyłkowe kliknięcie albo grupa niegotowa: **Przerwij**, taka próba się nie liczy.
- Po 45 sekundach próba kończy się sama.
- Przycisk grupy jest szary: jej program nie działa, trzeba uruchomić `uruchom.bat`.
- Palce odczytane, a zegar idzie dalej („czekam na program grupy”): w programie grupy jest błąd w zadaniu 3 albo 4, `test.bat` powie który.
- Z uruchomionym `make pokaz-start` jest też przycisk **Pokaz**: Paweł może najpierw pokazać, jak to wygląda.

## Pytania na koniec (3 min)

Są na czwartej stronie instrukcji. Dwa wystarczą:

- Dlaczego punkty dłoni idą z QoS 0, a PIN z QoS 1? *Klatek jest dużo i następna zastąpi zgubioną. PIN jest jeden.*
- Kto wysłał `offline`, gdy zamknęliście okno krzyżykiem? *Broker, to Last Will. Program nie zdążył się pożegnać.*

## Gdy coś się sypie

| Co | Reakcja |
| --- | --- |
| Kamera gubi dłoń | Dłoń w ramce na małym obrazie, od połowy do trzech czwartych wysokości, światło z przodu. |
| Kamera nie działa wcale | **Narzędzia → Odtwórz nagraną dłoń**: gesty i palce z nagrań. Do sejfu: **Cyfry do sejfu albo wyścigu**. Zadania zaliczają się tak samo. W wyścigu ten sam przycisk (**Cyfry do sejfu albo wyścigu**) pokazuje sekwencję grupy, klika się go po odliczaniu. |
| Grupa zepsuła `main.py` | Ctrl+Z, a jeśli to nie pomaga: pobrać zestaw jeszcze raz ze strony `http://<adres Pi>:8080/kit/`. |
| Grupa utknęła na dobre | Rozwiązania są w tym dokumencie i w `lab/rozwiazanie/main.py`. |
| Brakuje czasu | W finale tylko jedna runda. Zadanie 4 można skrócić, wpisując rozwiązanie na projektorze. |
| Zostaje czas | Bonus z kciukiem i doświadczenia ze strony 3 instrukcji (`podglad.bat`, Last Will). |

Bonus, rozwiązanie:

```python
return hand.distance(4, 17) > hand.distance(3, 17)
```
