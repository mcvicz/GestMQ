# Próba w sali: co może nie zadziałać na komputerach i co wtedy

Uzupełnienie planu zajęć (`04-plan-przeprowadzenia-zajec.pdf`, część „Wizyta w sali”).

**Zasada:** na komputerach w sali niczego nie instalujemy i nic nie pobiera się z internetu. Zestaw grupy ma w środku własnego Pythona dla Windows, bibliotekę MQTT (paho) i nagrane dłonie. Do działania potrzebuje tylko połączenia z Pi w sieci sali (port 1883). To odróżnia nas od grupy, której Arduino IDE próbowało w sali pobierać frameworki: u nas nic nie zależy od internetu, instalatora ani konta administratora.

Komputery sprawdza teraz jeden plik z zestawu, **`sprawdz.bat`**. Kontroluje Pythona, folder, oznaczenie „pobrane z internetu”, proxy, adres komputera, porty 1883/8080/9001, broker, serwer laba i obraz z kamery. Wynik pokazuje na ekranie, zapisuje do `raport-<komputer>.txt` i wysyła na Pi. Na laptopie `make sala BROKER=<adres Pi>` pokazuje jedną linię na komputer: READY, WARNINGS albo BROKEN, a pod spodem wszystko, co nie jest OK.

## Przed wizytą (u siebie)

- [ ] Pi działa stabilnie na tym sprzęcie, który będzie na zajęciach. Jeśli przechodzimy na Pi 5, robimy to **przed** wizytą.
- [ ] Zasilacz Pi wpięty prosto do gniazdka, bez listw i przedłużaczy niewiadomej jakości. 11.12 system na karcie się uszkodził; podejrzewamy listwę z zanikami prądu, ale tego nie potwierdziliśmy. Pi wyłączamy przez `sudo poweroff`, nigdy wyciągnięciem wtyczki.
- [ ] Kamera USB od prowadzącego i moduł LED (BTE18-09A) podłączone i sprawdzone na Pi.
- [ ] Kamera sprawdzona z odległości, z której będą pokazywane gesty: otwarta dłoń, pięść, V, palec wskazujący, liczby od 1 do 4 i przesunięcie dłoni w lewo i w prawo. W próbie 24.12 z kamerą USB 320×240 najsłabiej działały kciuki, zwłaszcza w dół, dlatego nie ma ich już w zadaniach. W słabym świetle kamera daje 8 klatek/s: potrzebne światło z przodu, a na zapas dobrze mieć drugą kamerę. Do tego jedna pełna runda sejfu i jeden wyścig.
- [ ] Po udanej próbie: klon karty SD na drugą kartę (`sudo dd if=/dev/rdiskN of=gestmq.img bs=4m`, potem zapis na zapasową kartę).
- [ ] Slajdy offline: `docs/05-wyklad-slajdy.pdf` na laptopie. Laptop połączony z Wi-Fi GestMQ nie ma internetu, więc slajdy z przeglądarki się nie otworzą. Strzałki działają w podglądzie PDF, więc gesty też.
- [ ] Na pendrivie `gestlab-windows.zip` (`make kit`, plik w `dist/kit/`) na wypadek, gdyby nie dało się pobrać zestawu z Pi.
- [ ] Laptop: wyłączone VPN-y; terminal ma uprawnienie Dostępność (gesty naciskają klawisze); usypianie wyłączone (`caffeinate -d`); tryb Nie przeszkadzać.

## Pytania do prowadzącego albo administratora (przed wizytą)

1. Czy komputery czyszczą się po restarcie (Deep Freeze itp.)? Jeśli tak, zestawy pobieramy w dniu zajęć, około 2 minut na komputer.
2. Czy obce urządzenie (Pi) dostanie adres w sieci sali po kablu? Czy potrzebna jest rejestracja adresu MAC albo 802.1X? Czy jest wolne gniazdo przy projektorze? Najlepiej rezerwacja DHCP dla Pi, wtedy adres się nie zmienia.
3. Czy student może uruchamiać programy z Pulpitu albo Pobranych (AppLocker, zasady ograniczeń)? Czy cmd i PowerShell są dostępne?
4. Czy działają pendrive'y?
5. Czy każda grupa ma konto, na które się zaloguje?
6. Czy jest wejście HDMI do projektora dla laptopa i kabel na miejscu?

## Wizyta: kolejność

1. Pi kablem do sieci sali, zasilacz prosto do gniazdka. Laptop na Wi-Fi GestMQ, `http://10.42.0.1:8080/lab.html`. Adres Pi w sieci sali jest w nagłówku.
2. `make sala-clear BROKER=10.42.0.1`, żeby zacząć od czystej listy raportów.
3. Na każdym komputerze: komenda PowerShell grupy ze strony `http://<adres Pi>:8080/kit/` (folder `gestlab` na pulpicie), potem `sprawdz.bat`. Zapisać każde okno ostrzeżenia Windows.
4. Na jednym komputerze zestaw pobrany **przeglądarką**, rozpakowany przez „Wyodrębnij wszystkie”, i też `sprawdz.bat`. Tak zrobią studenci, którzy nie użyją PowerShella.
5. `make sala BROKER=10.42.0.1`: każdy komputer ma mieć READY.
6. Na każdym komputerze `test.bat` i `uruchom.bat`: kafelek grupy na lab.html ma być online. Z laptopa `make groups BROKER=10.42.0.1` symuluje cztery grupy naraz z rozwiązaniem wzorcowym, przed kamerą wszystkie zaliczają zadania.
7. Restart jednego komputera: czy folder `gestlab` przetrwał.
8. Projektor: lab.html czytelny z ostatniego rzędu, slajdy z PDF, dłoń przesunięta w lewo przełącza slajd.
9. Kamera w docelowym miejscu, ustawiona poziomo, na wysokości dłoni. Światło z przodu, w kadrze żadnych lamp ani okna: pod światło dłoń robi się ciemna i detektor jej nie widzi. Kamera zamontowana do góry nogami albo na boku: `GESTMQ_ROTATE` w `/etc/gestmq/gestmq.env`. Dashboard pokazuje co najmniej 10 klatek na sekundę. Do ustawiania służy `make kamera`: dłoń na środku, od połowy do trzech czwartych wysokości obrazu, żadnej podpowiedzi na żółto. Poniżej 15 klatek/s jest za ciemno.
10. Zdjęcia: gniazdka, stół przy projektorze, numer sali, kartka z adresem Pi.

## Co może się wysypać i co wtedy

| Objaw | Po czym poznać | Co robimy |
|---|---|---|
| Pi nie dostaje adresu w sieci sali | brak adresu sali w nagłówku lab.html; `sprawdz.bat`: port 1883 BŁĄD | Rejestracja albo rezerwacja MAC u administratora. Inaczej własny switch: komputery i Pi wpięte do niego, Pi rozdaje adresy (do przygotowania przed zajęciami, jeśli wizyta to pokaże). |
| Adres Pi zmienia się po restarcie | inny adres w nagłówku niż na kartce | Zestawy mają w `main.py` stary SERVER: pobrać je jeszcze raz albo poprawić SERVER. Na stałe: rezerwacja DHCP. |
| Przeglądarka blokuje pobieranie przez HTTP | ostrzeżenie o niebezpiecznym pobieraniu | Komenda PowerShell ze strony zestawu (omija przeglądarkę) albo pendrive. |
| Windows pyta o zgodę przy plikach .bat | `sprawdz.bat`: „oznaczenie z internetu” UWAGA | Kliknąć „Uruchom”. Przed rozpakowaniem: prawy przycisk na zipie, Właściwości, „Odblokuj”. Zestaw z PowerShella nie ma tego oznaczenia. |
| Zasady blokują programy z profilu użytkownika | `python.exe` się nie uruchamia albo komunikat administratora | Rozpakować w folderze, który administrator dopuszcza (np. `C:\Temp`, `D:\`). Jeśli w sali jest zainstalowany Python, `uruchom.bat` sam go użyje (`py`). |
| cmd jest zablokowany | okno .bat od razu się zamyka | W PowerShellu, w folderze gestlab: `.\python\python.exe start.py main.py` |
| Ktoś uruchomił .bat z wnętrza zipa | `uruchom.bat` i `sprawdz.bat` piszą, żeby najpierw rozpakować | „Wyodrębnij wszystkie”, potem uruchomić z nowego folderu. |
| Komputery czyszczą się po restarcie | folder `gestlab` znika | Zestawy pobieramy w dniu zajęć. |
| Proxy w systemie | `sprawdz.bat`: proxy UWAGA | MQTT działa mimo proxy. Strona zestawu: wyjątek dla adresu Pi albo pendrive. |
| Literówka albo złe wcięcie w `main.py` | `uruchom.bat` pokazuje po polsku linię i przyczynę (Tab zamiast spacji, brak dwukropka, kodowanie pliku) | Poprawić, zapisać, uruchomić jeszcze raz. |
| Pi zrestartowało się w trakcie zajęć | usługi na chwilę offline | Poczekać: usługi wracają po około pół minuty, Wi-Fi GestMQ po minucie lub dwóch. Punkty grup są zapisane na karcie i wracają same. Zeruje je tylko przycisk na lab.html. |
| Pi nie startuje | brak Wi-Fi GestMQ, zielona dioda nie miga | Zapasowa karta SD. Jeśli dalej nic: laptop jako serwer (`make server-local`, kamera laptopa), laptop kablem do sieci sali, grupy wpisują adres laptopa w SERVER. |
| Kamera działa, ale nie widzi dłoni | lab.html pisze „Kamera działa, ale nie widzi dłoni” albo szkielet dłoni miga | Usunąć lampy i okno z kadru, doświetlić dłoń z przodu, podejść bliżej. |
| Kamera nie daje obrazu | lab.html pisze „brak kamery” albo „brak klatek” | Ponowne podłączenie kamery, restart `gestmq-detector`. W ostateczności nagrane dłonie (`make replay NAME=...`), a do sejfu i wyścigu Narzędzia → Cyfry do sejfu albo wyścigu; swój kod grupy sprawdzają w `test.bat`. |
| Za wolno na Pi 4 | mniej niż 10 klatek na sekundę | Mniejsza rozdzielczość kamery albo Pi 5. |
| Laptop bez internetu | slajdy w przeglądarce się nie ładują | Slajdy z PDF. |
| Listwa zasilająca | Pi się restartuje, potem nie startuje | Zasilacz prosto do gniazdka, zapasowa karta. |
