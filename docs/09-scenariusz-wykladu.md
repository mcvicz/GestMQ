# Scenariusz wykładu

Tekst do każdego slajdu, do wydrukowania. Plik powstaje z `docs/wyklad/scenariusz.py` (`make scenariusz`), poprawki wpisujemy tam.

*[Kursywą w nawiasach]* są wskazówki, czego nie czytamy na głos. Czas w nagłówku to minuta, w której slajd się zaczyna, liczona samym mówieniem w tempie 120 słów na minutę, bez pytań i przerw.

| Kto | Slajdy | Mówienie |
| --- | --- | --- |
| Sara | 1–11 | 12 min |
| Kuba | 12–20 | 11 min |
| Paweł | 21–24 | 2 min |

## Sara

### 1. GestMQ (0:00)

Dzień dobry. Jesteśmy Sara, Kuba i Paweł, a przez najbliższe półtorej godziny pokażemy wam, jak urządzenia przesyłają sobie dane przez protokół MQTT. Zrobimy to na przykładzie, który za chwilę zobaczycie w działaniu: kamera przy Raspberry Pi rozpoznaje dłoń, a wy napiszecie programy, które na te dane reagują. I od razu pierwsza ciekawostka: slajdy przełączam od tej chwili ruchem dłoni przed kamerą. *[otwarta dłoń, potem przesunięcie w lewo; jeśli slajd nie przeskoczy, kciuk w górę albo strzałka na klawiaturze]*

### 2. 90 minut: wykład, demo, laboratorium (0:30)

Plan jest prosty. Najpierw około pół godziny teorii. Ja opowiem o samym MQTT, czyli o tym, jak działa komunikacja przez pośrednika, a Kuba pokaże, jak z tych klocków zbudowaliśmy cały system na Raspberry Pi. Potem Paweł przez kilka minut pokaże demo na żywo, łącznie z tym, co się dzieje, kiedy coś się psuje. Większość zajęć, około pięćdziesięciu minut, to laboratorium. Każda grupa siada przy jednym komputerze i pisze mały program w Pythonie, który rozpoznaje gest. Spokojnie: nie trzeba umieć dużo programować, instrukcja prowadzi krok po kroku. Wszystko, o czym za chwilę powiemy, przyda się wam w zadaniach.

### 3. MQTT: jak urządzenia rozmawiają przez pośrednika (1:19)

Pierwsza część: MQTT. Zacznijmy od problemu, który ten protokół rozwiązuje, bo bez tego trudno zrozumieć, po co są wszystkie te tematy i poziomy QoS.

### 4. Urządzenia, które muszą ze sobą rozmawiać (1:31)

Wyobraźcie sobie kilka urządzeń, które muszą wymieniać dane. U nas to kamera, wasze programy, serwer laboratorium i projektor. Gdyby rozmawiały bezpośrednio, kamera musiałaby znać adres każdego odbiorcy, a każdy odbiorca co chwilę pytałby: czy jest coś nowego? Tak działa zwykłe HTTP: klient pyta, serwer odpowiada. Przy kilku urządzeniach to jeszcze działa, ale każde nowe urządzenie oznacza zmianę konfiguracji u wszystkich, a większość pytań kończy się odpowiedzią: nic nowego. MQTT odwraca ten układ. Każde urządzenie łączy się tylko raz, z jednym pośrednikiem, czyli brokerem. Kto ma coś do powiedzenia, publikuje to w chwili, gdy to się dzieje, a broker od razu przekazuje wiadomość tym, którzy słuchają. Protokół powstał w 1999 roku w IBM, do monitorowania rurociągów przez drogie i zawodne łącza satelitarne. Stąd jego cechy: bardzo mały narzut, bo najmniejszy nagłówek ma dwa bajty, i wbudowane potwierdzenia. Dziś to otwarty standard OASIS, w wersjach 3.1.1 i 5.0, i podstawa większości systemów internetu rzeczy. Znajdziecie go w czujnikach w inteligentnych domach, w samochodach, w licznikach energii i w fabrykach, czyli wszędzie tam, gdzie dużo małych urządzeń wysyła mało danych, ale często.

### 5. Publish/subscribe: nadawca i odbiorca się nie znają (3:00)

Ten wzorzec nazywa się publish/subscribe, czyli publikuj i subskrybuj. Po lewej nadawca, u nas kamera. Publikuje klatki, czyli wywołuje operację publish z nazwą tematu, po angielsku topic. Nie wie, kto te dane odbierze, i nie musi wiedzieć. Po prawej trzech odbiorców: wasz program, serwer laboratorium i dashboard na projektorze. Każdy z nich raz powiedział brokerowi: interesuje mnie ten temat, czyli wykonał subscribe. Broker trzyma listę subskrypcji i każdą wiadomość kopiuje do wszystkich zainteresowanych. Najważniejsza konsekwencja: nadawca i odbiorcy są od siebie niezależni. Możemy dołożyć czwartego odbiorcę, na przykład diody LED, a kamera nic o tym nie wie. Możemy wyłączyć dashboard, a reszta działa dalej. Na laboratorium wasz program będzie najpierw jednym z tych odbiorców, a potem także nadawcą, bo sam będzie wysyłał zgłoszenia do serwera. Jedna uwaga: broker to pojedynczy punkt, przez który idzie wszystko. Jeśli padnie, nikt z nikim nie porozmawia. Dlatego w dużych systemach brokerów jest kilka, połączonych w klaster. U nas wystarczy jeden, bo cały system mieści się w jednej sali.

### 6. Topici: hierarchia jak ścieżka do pliku (4:22)

Skoro wszystko kręci się wokół tematów, zobaczmy, jak wyglądają. Topic to zwykły napis z ukośnikami, podobny do ścieżki pliku. Nie trzeba go nigdzie zakładać: istnieje w chwili, gdy ktoś na niego publikuje albo go subskrybuje. W naszym projekcie trzymamy się jednego schematu: najpierw nazwa projektu, potem kto, a na końcu co. Na przykład gestmq, detector, hand to strumień punktów dłoni z detektora, a gestmq, g3, claim to zgłoszenia grupy trzeciej. Przy subskrypcji można użyć dwóch znaków specjalnych. Plus zastępuje dokładnie jeden poziom: gestmq, plus, status oznacza status każdej usługi i każdej grupy. Krzyżyk zastępuje wszystko poniżej, więc gestmq, krzyżyk to cały ruch projektu. Ważne: te znaki działają tylko przy subskrypcji. Publikuje się zawsze na jeden konkretny temat. W zadaniu dodatkowym sami pobawicie się tymi znakami w podglądzie ruchu. Dobra praktyka przy projektowaniu tematów: od ogólnego do szczegółowego, bez spacji i polskich znaków, i jeden stały schemat w całym systemie. Wtedy jedną subskrypcją z plusem albo krzyżykiem łapiecie dokładnie to, czego potrzebujecie.

### 7. QoS: ile kosztuje pewność dostarczenia (5:43)

Teraz najciekawsza część: co zrobić, gdy sieć zawodzi. MQTT ma trzy poziomy gwarancji dostarczenia, nazywane QoS. Poziom zero to wyślij i zapomnij: jeden pakiet, bez potwierdzenia, wiadomość może zginąć. Poziom jeden to co najmniej raz: odbiorca potwierdza pakietem PUBACK, a jeśli potwierdzenie nie przyjdzie, nadawca wysyła jeszcze raz. Wiadomość nie zginie, ale może dojść dwa razy. Poziom dwa to dokładnie raz, ale kosztuje cztery pakiety na każdą wiadomość. Jak wybraliśmy? Klatki dłoni lecą od ośmiu do piętnastu razy na sekundę i liczy się tylko najnowsza. Jeśli jedna zginie, za chwilę przyjdzie następna, więc QoS zero. Zgłoszenia grup i odpowiedzi serwera nie mogą zginąć, więc QoS jeden. A co z duplikatami? Każde zgłoszenie ma numer. Serwer, który drugi raz zobaczy ten sam numer, odpowiada tak samo i nie zalicza niczego drugi raz. Tak robi większość prawdziwych systemów zamiast QoS dwa. I jeszcze jedno: QoS dotyczy jednego odcinka, od klienta do brokera albo od brokera do klienta, a broker dostarcza z niższym z dwóch poziomów, publikacji i subskrypcji. Czyli jeśli kamera publikuje z QoS zero, a wy subskrybujecie z QoS jeden, i tak dostaniecie QoS zero. Wybór poziomu to zawsze kompromis między pewnością a kosztem: więcej pakietów to więcej ruchu i większe opóźnienie.

### 8. Retained i Last Will: stan, który zna każdy (7:24)

Dwie kolejne funkcje dotyczą stanu. Pierwsza to wiadomość zatrzymana, po angielsku retained. Zwykła wiadomość trafia tylko do tych, którzy akurat słuchają. Wiadomość z flagą retained broker dodatkowo zapamiętuje i od razu oddaje każdemu, kto zasubskrybuje temat później. Dzięki temu dashboard otwarty w połowie zajęć od razu wie, które grupy są połączone i co już zaliczyły. Druga funkcja to Last Will, czyli testament. Klient przy łączeniu się zostawia u brokera wiadomość, którą broker ma opublikować w jego imieniu, jeśli klient zniknie bez pożegnania. Spójrzcie na przykład na dole. Grupa trzecia przy połączeniu zostawia testament: status offline. Zaraz potem sama publikuje status online, też jako retained. Jeśli program padnie, ktoś zamknie okno albo wyjmie kabel, broker sam opublikuje offline. Przy zwykłym wyjściu przez Control C program wysyła offline sam i testament nie jest potrzebny. W demo zabijemy jedną z usług i zobaczycie testament na żywo. Te dwie funkcje świetnie działają razem: testament ustawia status offline, a ponieważ jest wiadomością retained, każdy, kto później zapyta o status, od razu dostanie prawdę.

### 9. Kiedy broker zauważy, że klienta nie ma (8:48)

Skąd broker wie, że klient zniknął? To zależy od tego, co się stało. Jeśli proces zostanie zabity, system operacyjny zamyka połączenie TCP i broker publikuje testament od razu, w zero sekund. Gorzej, gdy po prostu znika sieć: połączenie wisi i nikt go nie zamyka. Dlatego klient przy łączeniu podaje czas keepalive, u nas dziesięć sekund. Jeśli przez ten czas nic nie wysyła, sam wysyła krótki ping. Broker czeka półtora raza dłużej, czyli około piętnastu sekund, i dopiero wtedy uznaje klienta za utraconego. Trzecia liczba dotyczy sesji. Laptop, który przełącza slajdy, ma trwałą sesję na sześćdziesiąt sekund. Jeśli na chwilę straci Wi-Fi, broker przechowa dla niego wiadomości z QoS jeden i odda je po powrocie. W laboratorium, w jednym z zadań dodatkowych, sami zmierzycie różnicę między zamknięciem programu przez Control C a zamknięciem okna krzyżykiem.

### 10. Żądanie i odpowiedź przez publish/subscribe (9:54)

Wersja piąta MQTT dodała coś, czego bardzo brakowało: wygodne żądanie i odpowiedź przy zachowaniu modelu publish/subscribe. Tak wygląda zgłoszenie grupy trzeciej. Grupa publikuje na swój temat claim i dokłada dwie właściwości pakietu. Response Topic mówi, gdzie odpowiedzieć, u nas gestmq, g3, result. Correlation Data to identyfikator zgłoszenia. Serwer odpowiada na wskazany temat i kopiuje ten sam identyfikator, więc program wie, na które ze swoich zgłoszeń dostał odpowiedź, nawet gdy wysłał ich kilka naraz. W poprzedniej wersji trzeba było takie pola wkładać do treści wiadomości i każdy robił to po swojemu. Trzecia przydatna właściwość to Message Expiry, czyli termin ważności. Polecenie następny slajd jest ważne pięć sekund. Jeśli laptop był w tym czasie odłączony, broker po pięciu sekundach je wyrzuca, zamiast nagle przewinąć slajd minutę później. Liczby na slajdzie są przykładowe, prawdziwe zobaczycie w swojej konsoli. MQTT 5 dodał też kody powodów rozłączenia, właściwości użytkownika i wspólne subskrypcje do rozkładania pracy między kilku odbiorców, ale tych dziś nie używamy.

### 11. Broker nie wie, co znaczą wiadomości. Wie tylko, kto słucha jakiego tematu. (11:14)

Jeśli macie zapamiętać z tej części jedno zdanie, to właśnie to. *[pauza]* Broker nie wie, co znaczą wiadomości. Wie tylko, kto słucha jakiego tematu. Całe znaczenie danych, czyli co jest gestem i kto zaliczył zadanie, siedzi w programach na brzegach systemu. Dlatego można dokładać nowe elementy bez ruszania starych. Kuba pokaże teraz, jak to wygląda w naszym systemie.

## Kuba

### 12. GestMQ: jak zbudowaliśmy system na Raspberry Pi (11:42)

Dzięki. Druga część: nasz system, GestMQ. Pokażę, z czego się składa, co dzieje się z jednym gestem, jak to działa na Raspberry Pi i ile to wszystko trwa.

### 13. Całą pracę robi Raspberry Pi (11:56)

Cały system działa na jednym Raspberry Pi. Na górze po lewej kamera, a pod nią detektor, czyli program, który dostaje obraz i za pomocą biblioteki MediaPipe znajduje na nim dłoń. W środku broker Mosquitto, ten sam pośrednik, o którym była mowa w pierwszej części. Po prawej cztery usługi, które z niego korzystają. Mapper zamienia rozpoznane gesty na polecenia, na przykład przesunięcie dłoni w lewo na następny slajd. Serwer laboratorium sprawdza wasze zgłoszenia i zalicza zadania. Strona na porcie osiem tysięcy osiemdziesiąt to dashboard, który widzicie na projektorze, i miejsce, z którego pobiera się zestaw dla grup. Diody LED mrugają przy trafieniach. Ważna rzecz: każdy z tych prostokątów to osobny program i osobny klient MQTT. Nawet na tym samym urządzeniu nie rozmawiają ze sobą bezpośrednio, tylko przez broker. Dzięki temu każdy można osobno wyłączyć, zrestartować albo podmienić. Po prawej stronie to, co jest poza Pi. Laptop z projektorem łączy się z siecią Wi-Fi, którą wystawia samo Raspberry Pi, i tylko wyświetla. Wasze komputery łączą się z Pi przez sieć tej sali. Nie ma tu żadnej chmury ani internetu: cały system działa w tej sali, offline. To był jeden z naszych głównych celów: na zajęciach nie można liczyć na internet, więc wszystko, czego potrzebujecie, łącznie z Pythonem w waszym zestawie, przychodzi z Raspberry Pi.

### 14. Jedno trafienie w 6 krokach (13:42)

Prześledźmy jedno trafienie, krok po kroku. Kamera robi klatkę, detektor znajduje na niej dłoń i publikuje dwadzieścia jeden punktów z QoS zero. To krok pierwszy. Broker rozsyła tę klatkę do wszystkich subskrybentów: do waszego programu i jednocześnie do serwera laboratorium, który zapamiętuje ostatnią minutę klatek. To krok drugi. Wasz program sprawdza, czy na kilku klatkach z rzędu widać wasz gest. Jeśli tak, wysyła zgłoszenie z QoS jeden, a w nim numer klatki, na której ten gest zobaczył. To kroki trzeci i czwarty. Teraz najważniejsze: serwer nie wierzy na słowo. Bierze swoją kopię tej samej klatki i sam liczy palce albo sprawdza gest. Jeśli się zgadza, odpowiada OK i zalicza zadanie. Jeśli nie, pisze, co sam zobaczył, na przykład: serwer policzył cztery palce. To krok piąty. W szóstym odpowiedź trafia do waszego programu, a zaliczone zadanie, jako wiadomość retained, na projektor. Dzięki numerowi klatki serwer wie też, ile czasu minęło od zrobienia zdjęcia do waszego zgłoszenia. I zauważcie: w żadnym momencie nikt nie łączy się z nikim bezpośrednio, wszystko idzie przez broker. Ten sam schemat, zgłoszenie z numerem i weryfikacja po stronie serwera, spotkacie w wielu prawdziwych systemach, na przykład w płatnościach: klient zgłasza, ale to serwer decyduje.

### 15. Dłoń to 21 punktów, nie obraz (15:20)

Co dokładnie wysyła detektor? Nie obraz, tylko liczby. MediaPipe to biblioteka Google do rozpoznawania dłoni, twarzy i sylwetki. Działa w trzech etapach. Najpierw szuka na obrazie dłoni. Potem dopasowuje do niej dwadzieścia jeden punktów: nadgarstek ma numer zero, a każdy palec ma cztery punkty, od nasady do czubka. Czubki palców to punkty cztery, osiem, dwanaście, szesnaście i dwadzieścia. Na końcu mały klasyfikator nazywa gest, na przykład Thumb_Up albo Victory, i podaje pewność od zera do jednego. Każdy punkt ma współrzędne x i y, liczone jako ułamek szerokości i wysokości obrazu, oraz z, czyli głębokość względem nadgarstka. Jedna klatka zapisana jako JSON to około sześćset pięćdziesiąt bajtów. Wasze programy dostają tylko te punkty, bez obrazu. Mały podgląd z kamery na projektorze idzie osobnym tematem i tylko wtedy, gdy ta strona jest otwarta. Dla sieci to duża różnica: sześćset pięćdziesiąt bajtów zamiast kilkudziesięciu kilobajtów na klatkę. W zadaniu trzecim z tych punktów sami policzycie wyprostowane palce. Podpowiem tylko tyle: wystarczy porównywać odległości od nadgarstka. Ten rysunek znajdziecie też w swoim zestawie jako plik dlon.png. Jedna pułapka: obraz jest odbity jak w lusterku, a współrzędna y rośnie w dół, nie w górę. Dlatego bezpieczniej porównywać odległości niż same współrzędne, bo odległość nie zależy od tego, czy dłoń jest pionowo, czy bokiem.

### 16. Topici w naszym systemie (17:04)

Tak wygląda pełna lista tematów, z których korzysta system. Zwróćcie uwagę na zasadę wyboru, bo nie jest przypadkowa. Strumień, w którym liczy się tylko najnowsza wartość, czyli klatki dłoni, idzie z QoS zero i bez retained. Zdarzenia i polecenia, które nie mogą zginąć, idą z QoS jeden: potwierdzony gest, polecenie dla laptopa, wasze zgłoszenia i odpowiedzi serwera. Polecenie dla laptopa ma dodatkowo termin ważności pięć sekund, o którym była mowa w pierwszej części. A stan, który ktoś może chcieć poznać później, czyli status usług i postęp grup, publikujemy jako retained. Dzięki temu każdy nowy odbiorca od razu wie, jak wygląda sytuacja, i nie musi czekać na kolejną zmianę. Ta tabela jest też w ściądze na końcu instrukcji laboratoryjnej, przyda się wam w zadaniach dodatkowych.

### 17. Sieć: Pi łączy laptop i salę (18:06)

Zanim przejdziemy do samego Raspberry Pi, jeszcze sieć, bo bez niej nic by nie działało. Pi ma dwa interfejsy sieciowe i używamy obu. Kablem Ethernet jest podłączone do sieci tej sali i dostaje z niej adres. Ten adres widzicie u góry projektora i on jest wpisany w waszym zestawie, więc wasze komputery łączą się z Pi właśnie przez sieć sali. Drugi interfejs to Wi-Fi. Jeśli Pi po uruchomieniu nie znajdzie żadnej znanej sieci bezprzewodowej, po czterdziestu pięciu sekundach samo włącza własną sieć Wi-Fi o nazwie GestMQ, z adresem dziesięć czterdzieści dwa zero jeden. Z nią łączy się nasz laptop z projektorem. Dzięki temu laptop w ogóle nie musi wchodzić do sieci uczelni, a wykład i demo działają nawet wtedy, gdyby sieć sali miała problem. Na Pi działają trzy usługi sieciowe. Port tysiąc osiemset osiemdziesiąt trzy to zwykłe MQTT po TCP, z niego korzystają wasze programy. Port dziewięć tysięcy jeden to MQTT przez WebSocket, bo przeglądarka nie umie otworzyć gołego połączenia TCP, a dashboard działa w przeglądarce. Port osiem tysięcy osiemdziesiąt to strona z dashboardem i zestawem do pobrania.

### 18. Każda usługa to osobny unit systemd (19:36)

Kilka słów o tym, jak to wszystko działa na samym Raspberry Pi. Każda usługa to osobna jednostka systemd, czyli menedżera usług w Linuksie. Wszystkie są zebrane w jeden target, gestmq.target, więc po włączeniu zasilania Pi samo uruchamia cały system, bez logowania się i bez wpisywania komend. Systemd pilnuje też, żeby usługi działały. Każda ma ustawione Restart on-failure z dwiema sekundami opóźnienia: jeśli program padnie, systemd po dwóch sekundach uruchomi go ponownie. W demo zobaczycie to na żywo: zabijemy detektor, broker opublikuje jego testament, a po dwóch sekundach detektor wróci. Logi każdej usługi czyta się poleceniem journalctl, na przykład journalctl minus u gestmq-detector. Usługi działają jako osobny użytkownik systemowy z ograniczonymi uprawnieniami, a całą instalację robi jedna komenda z laptopa: kopiuje kod na Pi, instaluje biblioteki i uruchamia wszystko od zera, w kilka minut.

### 19. Bezpieczeństwo: na zajęciach wyłączone (20:42)

Teraz uczciwie o tym, czego świadomie nie zrobiliśmy. Na zajęciach broker przyjmuje każdego, bez logowania i bez szyfrowania. W praktyce oznacza to, że każdy z was mógłby opublikować zgłoszenie w imieniu innej grupy. Prosimy, nie róbcie tego. Zrobiliśmy tak, bo pracujemy w zamkniętej sieci, a zabezpieczenia nie są tematem tych zajęć. W prawdziwym systemie dodaje się trzy warstwy. Pierwsza to szyfrowanie TLS, zwykle na porcie osiem osiem osiem trzy zamiast jeden osiem osiem trzy. Druga to uwierzytelnienie: login i hasło albo certyfikat klienta. Trzecia to lista uprawnień do tematów, czyli ACL. Na dole widzicie, jak taki wpis wygląda w Mosquitto: grupa trzecia może publikować tylko w swoich tematach i czytać strumień dłoni, ale nie może pisać za grupę pierwszą. To wszystko są ustawienia brokera. Programy klientów prawie się nie zmieniają, dochodzi tylko login albo certyfikat.

### 20. Ile to trwa: Raspberry Pi 5 (21:50)

Na koniec mojej części liczby, które zmierzyliśmy na Raspberry Pi 5, czyli na tym, które tu stoi. Rozpoznanie jednej klatki zajmuje dwadzieścia osiem milisekund, gdy dłoń jest już śledzona. Gdy w kadrze nie ma dłoni, MediaPipe szuka jej od zera na całym obrazie i to trwa trzydzieści dwie milisekundy. Zaczynaliśmy na Raspberry Pi 4 i tam było to dziewięćdziesiąt cztery i dwieście siedemnaście milisekund, więc zmiana płytki dała najwięcej. Dla porównania sieć: od wysłania klatki, przez program grupy, do zgłoszenia z powrotem na serwerze mija zwykle około piętnastu milisekund, i to przez Wi-Fi. A strumień dłoni to najwyżej około dziesięciu kilobajtów na sekundę na jednego odbiorcę, czyli drobiazg dla każdej sieci. Wniosek: nawet na szybszym Raspberry samo rozpoznanie trwa mniej więcej dwa razy dłużej niż cała droga przez sieć w obie strony. W zadaniu dodatkowym sami zmierzycie te czasy na swoich zgłoszeniach. To dobra lekcja ogólna: zanim zaczniecie optymalizować sieć, zmierzcie, gdzie naprawdę ucieka czas. Teraz oddaję głos Pawłowi, który pokaże wszystko na żywo.

## Paweł

### 21. Demo i laboratorium (23:12)

Dzięki. Teraz krótkie demo na żywo, a potem przechodzimy do waszej części.

### 22. Co zaraz zobaczycie (23:18)

*[Kroki i komendy: dokument 04, „Demo krok po kroku”.]* Najpierw termin ważności polecenia. *[Ctrl+C w terminalu klienta laptopa, Sara: dłoń w lewo, od razu uruchomić klienta ponownie: slajd przeskakuje.]* Broker przechował polecenie w sesji laptopa. *[Ctrl+C, dłoń w lewo, odczekać 10 sekund, uruchomić klienta: slajd stoi.]* Po pięciu sekundach broker je wyrzucił. *[lab.html]* Wskaźnik: Sara rysuje palcem w powietrzu, na projektorze zostaje ślad. To nie obraz, tylko 21 punktów przez MQTT. Gest perfect, czyli kciuk przy palcu wskazującym, steruje paskiem. *[Przycisk Media]* Otwarta dłoń zatrzymuje muzykę, przesunięcie w lewo pogłaśnia, w prawo ścisza: ten sam gest, inne znaczenie, decyduje mapper. Victory: konfetti. *[Widok techniczny; na Pi: sudo systemctl kill -s KILL gestmq-detector]* Zabiłem detektor bez pożegnania: broker od razu publikuje jego testament, status offline. Po dwóch sekundach systemd uruchamia go ponownie i za chwilę status wraca na online.

### 23. Wasz program otworzy sejf (24:02)

*[Przełączam tryb na Lab i zeruję tablicę.]* Teraz wasza kolej. Na pulpicie macie folder gestlab, a na biurku kartkę z krokami. Nie trzeba znać Pythona. Piszecie w jednym pliku, main.py, i tylko tam, gdzie są trzy kreski. Zadania są cztery. Najpierw zapalicie przez MQTT swoje diody na tej płytce. Potem wasz program rozpozna gest, a w trzecim zadaniu policzy palce. Na końcu jest sejf: Sara pokaże PIN palcami, a wasze programy same go odczytają i wyślą. A w finale każda grupa dostanie własną sekwencję i pokaże ją na czas. Każde zadanie najpierw pokażę na projektorze, potem robicie je u siebie. Dalej idziemy dopiero, gdy wszystkim działa. Kuba i ja chodzimy po sali, pytajcie śmiało. Zaczynamy od diod.

### 24. Dziękujemy (24:57)

Dziękujemy. Wyniki grup widzicie na tablicy. *[Ogłoszenie zwycięzców.]* Na koniec dwa pytania do was: dlaczego klatki idą z QoS zero, a PIN z QoS jeden? I kto publikuje status offline, gdy zamkniecie okno programu krzyżykiem? Kod i cała dokumentacja są na GitHubie, adres na slajdzie. Pytania?
