# Kaelia: routing modeli, tryby, podagenci i okno kontekstowe (projekt)

Status: projekt do akceptacji, 2026-12-01. Nic z tego dokumentu nie jest jeszcze zaimplementowane poza warstwą tras (`model_router.py`: Vercel AI Gateway / OpenRouter, wybór tańszej trasy).

Ceny w tabelach to **ceny katalogowe Vercel AI Gateway sprawdzone 2026-12-01** (USD za 1M tokenów, wejście / wyjście). Katalogu OpenRouter nie dało się odczytać ze środowiska deweloperskiego; router i tak porówna obie trasy na żywo. **Ocena jakości modeli w tabelach to wstępny osąd, nie wynik benchmarku**. Przed ustaleniem domyślnych przypisań trzeba je potwierdzić na naszych zadaniach (sekcja 11).

---

## 1. Pojęcia

| Pojęcie | Znaczenie |
| --- | --- |
| **Trasa** | Skąd model jest wywoływany: Vercel AI Gateway, OpenRouter, bezpośrednio OpenAI. Już działa. |
| **Rola** | Do czego model jest używany w danej chwili: rozmowa, planowanie, kod, kontekst, wyszukiwanie… |
| **Tryb** | Polityka przypisania modeli do ról: Zbalansowany (domyślny), Oszczędny, Maksymalny. |
| **Karta modelu** | Dane o modelu z katalogu: cena, kontekst, limit wyjścia, możliwości (narzędzia, JSON, vision, video, reasoning, web search), prywatność dostawców. |
| **Podagent** | Osobne wywołanie modelu w innej roli, z własnym, małym kontekstem i własnym limitem budżetu. Zwraca ustrukturyzowany wynik. |

Hierarchia decyzji (od najsilniejszej):

1. Ręczny wybór modelu przez użytkownika: jeden model do wszystkiego albo przypięcie modelu do roli.
2. Tryb: tabela ról → kandydaci.
3. Wymagania zadania: vision, wideo, długość kontekstu, narzędzia. Odrzucają kandydatów, którzy ich nie spełniają.
4. Trasa: tańsza z podłączonych.

## 2. Role

| Rola | Zadanie | Minimalne wymagania |
| --- | --- | --- |
| `router` | Klasyfikacja wiadomości: rola, złożoność, czy potrzebne vision/wyszukiwanie/kod. | JSON, szybki, bardzo tani |
| `chat` | Zwykła rozmowa, krótkie odpowiedzi. | dobry polski/angielski |
| `orchestrator` | Prowadzi zadanie: plan kroków, zleca podagentów, składa wynik. | narzędzia, JSON, ≥200k kontekstu |
| `planner` | Głębokie rozumowanie, architektura, trudne decyzje. | reasoning |
| `coder` | Pisanie i poprawianie kodu. | narzędzia, JSON, ≥128k kontekstu, ≥32k wyjścia |
| `long_runner` | Długie autonomiczne zadania na dużym kontekście. | ≥1M kontekstu, narzędzia, cache |
| `context_keeper` | Streszczenia, kompaktowanie, pamięć projektu, wybór plików do kontekstu. | JSON, długi kontekst, tani |
| `researcher` | Wyszukiwanie w sieci i dokumentacji jako podagent. | web search lub nasze narzędzie wyszukiwania |
| `vision` | Obrazy, zrzuty ekranu, PDF; wideo osobno. | wejście image (video gdy trzeba) |
| `reviewer` | Weryfikacja wyniku przed oddaniem: testy, zgodność z poleceniem. | reasoning, JSON |

Generowanie obrazów i wideo zostaje w istniejących modułach (`image_generation.py`, `video_render.py`). Ich wybór modelu już działa osobno.

## 3. Tryby

### Zbalansowany (domyślny, rekomendowany)
Najlepszy stosunek jakości do ceny w każdej roli. Drogie modele tylko tam, gdzie klasyfikator oznaczy złożoność `high`. Eskalacja do modelu z trybu Maksymalnego wymaga, żeby szacowany koszt kroku zmieścił się w budżecie wiadomości lub zadania.

### Oszczędny
Najtańszy model spełniający minimalne wymagania roli. Brak automatycznej eskalacji. Gdy zadanie przekracza możliwości (np. potrzebne vision, a najtańszy go nie ma), wybierany jest najtańszy model, który to ma.

### Maksymalny
Najlepszy dostępny model w każdej roli, bez względu na cenę. Budżet nadal obowiązuje jako twardy limit, a przed startem UI pokazuje szacunek kosztu. Context keeper i router też dostają mocniejsze modele, bo jakość streszczeń decyduje o jakości długich zadań.

### Własny i ręczny
- Własny: kopia dowolnego trybu z nadpisanymi rolami (np. Zbalansowany, ale `coder` = Claude Sonnet 5.5).
- Ręczny wybór jednego modelu (dzisiejsza lista) działa dalej: ten model obsługuje wszystkie role poza `router` i `context_keeper`, które zostają z trybu. Można to wyłączyć.

## 4. Propozycja przypisań (do weryfikacji)

Ceny: Vercel, USD / 1M tokenów, wejście/wyjście, 2026-12-01.

| Rola | Oszczędny | Zbalansowany (rek.) | Maksymalny |
| --- | --- | --- | --- |
| `router` | Gemini 2.5 Flash Lite (0,10/0,40) | Claude Haiku 5.5 (0,10/0,50 do 100k) | Claude Haiku 5.5 |
| `chat` | Claude Haiku 5.5 | Claude Sonnet 5.5 (2/10) | Claude Opus 5.5 (4/20) |
| `orchestrator` | DeepSeek V4 Flash (0,13/0,26)¹ | Kimi K3.1 Pro (2/10, 1M)¹ | Claude Fable 5.2 (8/40, 1M) |
| `planner` | DeepSeek V4 Pro (1,32/3,96)¹ | GPT-6.2 Sol (2/10); przy `high` → GPT-6.2 Astra (8/40) lub Claude Fable 5.2 | Claude Fable 5.2, zapas GPT-6.2 Astra |
| `coder` | MiniMax M2.7 (0,30/1,20)² | Kimi K2.7 Code (0,95/4, 256k) | Claude Opus 5.5 (4/20) |
| `long_runner` | DeepSeek V4 Flash (1M)¹ | Kimi K3.1 Pro (1M)¹ | Claude Fable 5.2 (1M) |
| `context_keeper` | Gemini 2.5 Flash Lite (1M) | Claude Haiku 5.5 (1M; uwaga: drożej powyżej 100k) | Claude Sonnet 5.5 |
| `researcher` | Gemini 3.1 Flash Lite (0,25/1,50, web search) | Gemini 3.8 Flash (0,75/3,75, web search) | GPT-6.2 Sol z web search |
| `vision` (obraz) | Gemini 3.1 Flash Lite | Gemini 3.8 Flash | Claude Fable 5.2 |
| `vision` (wideo) | Gemini 3.5 Flash Lite (0,30/2,50) | Gemini 3.8 Flash | Gemini 4 Neon (3/15) |
| `reviewer` | Claude Haiku 5.5 | Claude Sonnet 5.5 | Claude Opus 5.5 |

¹ Model ma w katalogu Vercela `varies_by_provider`, więc **dzisiejszy router go odrzuca** (sekcja 10, luka 1). Np. Kimi K3.1 Pro kosztuje u różnych dostawców od 1,40 do 2/10, a jeden dostawca liczy 12 za wyjście.
² MiniMax M2.7 nie ma w katalogu tagu `structured-output`. Do roli `coder` z natywnymi narzędziami przejdzie dopiero po sprawdzeniu, czy obsługuje `tools`/`response_format` u wybranego dostawcy.

Uwagi:
- „Fibre” nie istnieje w katalogu. Założyłem, że chodzi o **Claude Fable** (5.2 to najnowsza wersja). Do potwierdzenia.
- „2.7 code” to **Kimi K2.7 Code** (jest też MiniMax M2.7, ale to model ogólny).
- GPT-6.2 Astra jest tańszy od dotychczasowego GPT-6 Astra (8/40 zamiast 10/50) przy tej samej klasie.
- Warianty `-batch`, `-fast`, `-highspeed` nie są w tabeli. Batch to tryb asynchroniczny, a Fast kosztuje 2×. Mogą wejść później jako opcja „szybciej za więcej”.
- Kandydaci w konfiguracji to **lista uporządkowana**, nie jeden model. Gdy pierwszy jest niedostępny lub nie spełnia wymagań, wchodzi następny.

## 5. Wybór roli: klasyfikacja

Dwa etapy, żeby nie płacić za oczywiste przypadki:

1. **Reguły deterministyczne (0 USD):** tryb UI (Rozmowa/Zadanie), załączniki (obraz → `vision`, wideo → `vision:video`), jawne polecenia („wyszukaj”, „sprawdź w sieci” → `researcher`), istniejące wykrywanie intencji (`videoIntent`, budowanie aplikacji), powitania (już lokalne).
2. **Klasyfikator (`router`)** tylko gdy reguły nie rozstrzygną. Zwraca wyłącznie JSON:

```json
{"role": "coder", "complexity": "low|medium|high", "needs": ["vision", "web", "long_context", "tools"],
 "estimated_context_tokens": 12000, "language": "pl", "reason": "max 15 słów"}
```

Koszt jednej klasyfikacji to ułamki centa. Wynik i powód są zapisywane w zdarzeniach zadania i widoczne w UI („Wybrano: Kimi K2.7 Code, bo: zmiana w 3 plikach”).

## 6. Podagenci i przekazywanie zadań

Orkiestrator ma narzędzie `delegate`:

```json
{"role": "researcher", "brief": {
   "goal": "Ustal aktualne limity API X dla planu darmowego",
   "context": ["streszczenie: ...", "ref:file:src/api.py#L10-40"],
   "constraints": ["tylko źródła oficjalne", "max 3 wyszukiwania"],
   "done_when": "są liczby z datą i linkiem",
   "output_schema": "research_result_v1"},
 "budget_usd": 0.02, "max_steps": 6}
```

Zasady:
- Podagent dostaje **tylko brief i wskazane referencje**, nigdy całej historii. To główne źródło oszczędności.
- Wynik jest zawsze ustrukturyzowany: `summary`, `findings[]` (z `source`), `artifacts[]`, `confidence`, `open_questions[]`. Orkiestrator wpina do kontekstu streszczenie, a pełny wynik zostaje jako element do przywołania.
- Budżet podagenta to wydzielona część budżetu zadania. Gdy się skończy, podagent zwraca wynik częściowy, a nie błąd.
- Głębokość maksymalnie 1: podagent nie zleca dalej. Niezależni podagenci (np. 3 wyszukiwania) mogą działać równolegle.
- Wybór modelu multimodalnego: orkiestrator nie wybiera modelu, tylko rolę i wymagania (`needs: ["video"]`). Model dobiera tryb.

## 7. Prompty

Prompty są w repo, wersjonowane (`src/synvio/cloud/prompts/<rola>.md` + `schemas/*.json`). Wersja promptu trafia do zdarzeń zadania, żeby dało się porównywać wyniki.

Wspólna struktura promptu roli:
1. Kim jesteś i czego **nie** robisz (zakres roli).
2. Format wejścia (brief, referencje, streszczenie).
3. Format wyjścia: schemat JSON lub ścisły format tekstu.
4. Limity: kroki, długość, kiedy przerwać i zwrócić częściowy wynik.
5. Język: odpowiadaj w języku użytkownika; streszczenia wewnętrzne po angielsku. Angielski jest tańszy w tokenach i lepiej rozumiany przez wszystkie modele. Nazwy plików, kod i cytaty zostają dosłowne.

Do napisania jako pierwsze: `router`, `context_keeper` (schemat streszczenia), `delegate`/brief, `researcher`, `reviewer`. Prompty `orchestrator`/`coder` wywodzą się z obecnych promptów wykonawcy i Codex.

## 8. Okno kontekstowe

### 8.1 Model danych (Redis teraz, Postgres później)

Wątek (`thread`) to lista elementów:

```json
{"id": "itm_…", "kind": "system|user|assistant|tool_call|tool_result|file|summary|memory|delegate_result",
 "tokens": 1840, "token_source": "provider|estimate", "pinned": false, "excluded": false,
 "summarized_into": null, "ref": "file:src/app.py@sha", "created_at": "…", "role": "coder", "model": "…"}
```

Treść jest przechowywana osobno (jak dziś pliki projektu), więc lista jest lekka. Oryginały **nigdy nie są usuwane przez kompaktowanie**, tylko oznaczane `summarized_into`.

Dodatkowo każdy projekt ma **pamięć projektu**: krótki, ręcznie edytowalny dokument (cele, stos, decyzje, konwencje). Context keeper proponuje zmiany, użytkownik zatwierdza.

### 8.2 Składanie kontekstu przed wywołaniem

Budżet kontekstu = `min(okno modelu, limit trybu)` − rezerwa na odpowiedź. Kolejność (od najstabilniejszego, dla cache):

1. Prompt roli + narzędzia (stały prefiks, który trafia w cache).
2. Pamięć projektu.
3. Elementy przypięte.
4. Najnowsze streszczenie wątku.
5. Ostatnie N tur dosłownie.
6. Fragmenty wybrane przez context keepera pod bieżące zadanie (pliki, wyniki narzędzi).

Przy przekroczeniu najpierw skracane są stare wyniki narzędzi (zostaje nagłówek i ogon), potem starsze tury idą do streszczenia.

Limity trybów dla roboczego kontekstu (nie mylić z oknem modelu): Oszczędny 32k, Zbalansowany 96k, Maksymalny do 400k. Duży kontekst kosztuje przy każdym wywołaniu, więc długie okno to możliwość, nie domyślny stan.

### 8.3 Kompaktowanie

- Automatyczne przy 70% limitu roboczego albo na żądanie („Kompaktuj teraz”).
- Wykonuje `context_keeper` i zwraca stały schemat: `goal`, `state`, `decisions[]`, `files_touched[]`, `open_questions[]`, `next_steps[]`, `facts[]` (dosłowne liczby, nazwy, ścieżki).
- Narzędzie `recall(query)` pozwala modelowi pobrać oryginały streszczonych elementów, bo streszczenie zawsze coś gubi.
- Zmiana modelu na taki z mniejszym oknem powoduje przeliczenie i ewentualne kompaktowanie przed wywołaniem, a nie błąd dostawcy.

### 8.4 Wyświetlanie i zarządzanie (UI)

- **Licznik** przy kompozytorze: użyte / limit tokenów, pasek, szacowany koszt następnego wywołania.
- **Panel „Kontekst”:** lista elementów z rozmiarem; akcje przypnij / wyklucz / pokaż oryginał; podgląd streszczeń; edycja pamięci projektu; przyciski „Kompaktuj teraz” i „Nowy wątek ze streszczenia”.
- **Przy wiadomości:** która rola i model odpowiedziały, przez którą trasę, ile kosztowało.

### 8.5 API

```
GET  /api/threads/{id}/context          lista elementów + licznik
POST /api/threads/{id}/context/{item}   {pinned|excluded}
POST /api/threads/{id}/compact
GET  /api/projects/{id}/memory   PUT …  pamięć projektu
GET  /api/routing                        tryby, role, rozwiązane modele
PUT  /api/routing                        tryb domyślny / nadpisania ról
```

## 9. Konfiguracja

- `routing_profiles.json` w repo: domyślne tryby (role → uporządkowani kandydaci + wymagania + limity).
- Nadpisania właściciela w Redis (`routing:overrides`). UI edytuje tylko nadpisania, a domyślne wracają jednym kliknięciem.
- Każde rozwiązanie roli jest liczone na żywo z katalogu: kandydat → czy istnieje → czy spełnia wymagania → trasa. Gdy żaden kandydat nie pasuje, wybierany jest najtańszy model spełniający wymagania, a UI pokazuje ostrzeżenie.
- Prywatność: filtr dostawców. Katalog Vercela podaje dla każdego dostawcy `has_zdr` i `has_no_training`. Domyślnie wszystkie tryby wymagają `no_training`, a dla kodu prywatnego także ZDR, jeśli jest dostępne. OpenRouter dostaje `data_collection: deny` (już działa).

## 10. Luki w obecnym kodzie (do zrobienia przed trybami)

1. **`varies_by_provider` jest odrzucany.** Z listy wypadają m.in. Kimi K3.1 Pro, Kimi K3, DeepSeek V4 Flash/Pro, GPT-5.6 Sol. Rozwiązanie: pobierać endpointy dostawców danego modelu, rezerwować budżet po najwyższej cenie spośród dopuszczonych dostawców (po filtrze prywatności) i zapisywać koszt rzeczywisty.
2. **Karta modelu nie zawiera możliwości.** Parsery zapisują tylko cenę. Trzeba dodać okno kontekstu, limit wyjścia, tagi (vision, video-input, tool-use, reasoning, web-search, structured-output) i modalności wejścia.
3. **`RoutedEngine` nie obsługuje narzędzi, streamingu, obrazów ani `reasoning effort`.** Dziś to tylko tekst + JSON. Bez tego modele z gatewaya nie mogą być `coder`/`orchestrator`.
4. **Metering obsługuje tylko tekst.** Trzeba dodać obrazy, wyszukiwanie (stawka za wywołanie z katalogu) i podział budżetu na podagentów.
5. **Warianty `-batch`/`-fast` w katalogu** trzeba oznaczyć jako warianty, a nie osobne modele w liście.
6. **Historia i kontekst** są dziś zapisywane per zadanie. Brakuje modelu wątku i elementów z sekcji 8.

## 11. Ocena modeli przed ustaleniem domyślnych

Zestaw 20–30 naszych typowych zadań (rozmowa PL, poprawka kodu, nowa strona, długie zadanie, streszczenie długiej historii, zrzut ekranu z błędem, wyszukiwanie faktów). Każdy kandydat przechodzi zestaw raz, z twardym limitem budżetu. Oceniamy: wynik zadania (testy / ocena reviewera / ocena właściciela), koszt, czas. Dopiero wyniki zatwierdzają tabelę z sekcji 4. Ponowna ocena przy pojawieniu się nowej wersji modelu.

## 12. Etapy

1. Karta modelu z możliwościami + obsługa `varies_by_provider` + filtr prywatności (luki 1, 2, 5).
2. `routing_profiles.json`, rozwiązywanie ról, `GET/PUT /api/routing`, wybór trybu w UI jako zwykły przełącznik (3 tryby + ręczny model).
3. Klasyfikator (reguły + `router`) i zapis decyzji w zdarzeniach.
4. Model wątku, składanie kontekstu, licznik i panel kontekstu, kompaktowanie przez `context_keeper`, `recall`.
5. `RoutedEngine` z narzędziami/streamingiem/obrazami (luka 3) i rozszerzony metering (luka 4).
6. `delegate` + podagent `researcher`, potem `reviewer`.
7. Ocena modeli (sekcja 11) i zatwierdzenie domyślnych przypisań.

## 13. Pytania do właściciela

1. Czy „Fibre” to Claude Fable?
2. Czy tryb Oszczędny może używać dostawców bez ZDR (z `no_training`), czy wymagamy ZDR wszędzie przy kodzie?
3. Domyślne budżety na wiadomość/zadanie dla każdego trybu?
4. Czy Maksymalny ma pytać o potwierdzenie, gdy szacunek kroku przekracza np. 0,50 USD?
