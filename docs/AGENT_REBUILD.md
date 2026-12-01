# Przebudowa agentów Kaelii

Stan na 2026-12-01. Uzupełnia [MODEL_ROUTING_DESIGN.md](MODEL_ROUTING_DESIGN.md) (etapy 5–8).

## Punkt wyjścia

Cztery wykonawce z osobnymi pętlami i formatami (`runs/executors.py`):

| Wykonawca | Jak działa | Ograniczenia |
| --- | --- | --- |
| `codex` | Codex CLI w Vercel Sandbox, proxy z budżetem | tylko modele OpenAI; wolny start; czyta dużo kodu |
| `web-builder` | akcje JSON w treści; natywne narzędzia tylko dla GPT-6 przez Responses API | tekstowy protokół dla innych modeli, kompaktowanie „ostatnie 8 wiadomości” |
| `openjarvis-dev` | DeveloperAgent z testami Python | zależny od OpenJarvis i silnika OpenAI |
| `verify` | uruchamia testy, bez modelu | — |

## Cel

Jeden rdzeń agenta, niezależny od dostawcy: każdy model z Vercel AI Gateway / OpenRouter z natywnym wywoływaniem narzędzi, wspólne zabezpieczenia i oszczędzanie kontekstu, ten sam format zdarzeń i raportu (Live, Preview i karta zadania działają bez zmian), z rolami z trybu (`orchestrator`, `coder`, `researcher`, `reviewer`, `context_keeper`).

## Etap A — rdzeń (zrobione)

- `agent/tools.py`: narzędzia w formacie funkcji OpenAI-compatible: `list_files`, `read_file` (zakresy ≤200 linii), `search` (regex, kontekst ±1 linia, max 40 trafień), `write_file`, `edit_file`, `delete_file`, `finish`. Edycje przez `file_actions.apply`: te same zasady ścieżek, typów plików i blokady przepisywania całych plików.
- **Pamięć odczytów**: ponowny odczyt niezmienionego zakresu zwraca notatkę „Unchanged since step N” zamiast treści.
- Przycinanie wyników narzędzi (początek + koniec, 8000 znaków).
- `agent/loop.py`: do 6 wywołań narzędzi na turę, mapa plików w pierwszej wiadomości, deterministyczne kompaktowanie (system + zadanie + notatki z wcześniejszych kroków + 8 ostatnich pełnych tur), `LoopGuard` (powtórzona operacja na niezmienionych plikach, powtarzający się błąd, brak wywołań narzędzi), checkpoint po każdej zmianie, raport w formacie web-buildera.
- `RoutedEngine`: `tools`/`tool_choice`, wiadomości `tool` z `tool_call_id`, odczyt `tool_calls`; model bez obsługi narzędzi nie dostaje takiego zapytania. Metering wlicza definicje narzędzi i argumenty wywołań do rezerwacji.
- Wybór: model `agent:auto` (rola `coder` aktywnego trybu) albo ustawienie **Project builder → Kaelia Agent** w Modes & limits (Auto w zadaniach używa wtedy agenta zamiast Codexa). Domyślnie nadal Codex.
- Testy offline z modelem skryptowym; nie było płatnego wywołania.

## Etap B — sandbox i weryfikacja (zrobione)

- `agent/sandbox.py`: jedna jednorazowa maszyna Vercel Sandbox na zadanie, z przygotowanego obrazu deweloperskiego (Node, Playwright Chromium, starter z `node_modules`, `visual_review.py`). Bez sekretów i portów; sieć wyłączona, rejestr npm otwierany tylko na czas instalacji. Pliki synchronizowane przyrostowo (hash), limit życia maszyny 300 s, czas liczony w kosztach zadania.
- Narzędzia agenta: `run_command` (build, testy, lint; zmiany w maszynie nie są zapisywane — edycje tylko narzędziami plików) i `check_project` (dla `app`: `node_modules` z obrazu gdy lockfile zgodny ze starterem, inaczej `npm install`; `npm run build`; serwer podglądu; Chromium desktop + mobile: błędy konsoli, przepełnienie, puste strony; zrzuty).
- **Bramka weryfikacji**: `finish` jest przyjmowany dopiero, gdy najnowsze pliki przeszły `check_project`; w razie pominięcia sprawdzenie uruchamia się samo, a błąd wraca do agenta (najwyżej 2 wymuszone sprawdzenia). Raport mówi wprost, co sprawdzono (`build_and_render` / `render` / `build`), a nieudana weryfikacja to `verification_failed`, nie sukces.
- **Wzrok**: modele z możliwością `vision` dostają zrzuty po każdym sprawdzeniu i obrazy referencyjne z zadania; `RoutedEngine` wysyła obrazy jako części wiadomości, metering liczy je zachowawczo (2000 tokenów na obraz). Modele bez obrazów ich nie dostają.
- Zdarzenia w formacie Live (`command_started` / `command_result` / `browser_screenshot`). Bez przygotowanego obrazu agent działa jak w etapie A i mówi, że nic nie zostało zbudowane ani przetestowane.
- Nie zrobiono: klikanie interakcji (Playwright tylko renderuje), synchronizacja plików wygenerowanych w maszynie z powrotem (np. lockfile po `npm install`).

## Etap C — kontekst i pamięć (zrobione w większości)

- **Mapa repozytorium** (`agent/context.py`): od 12 plików mapa w pierwszej wiadomości zawiera symbole (funkcje, klasy, eksporty, komponenty, selektory CSS, id w HTML), rozmiar i liczbę linii; limit 7000 znaków. Wyciąganie symboli wyrażeniami regularnymi zamiast tree-sitter: bez nowej zależności, wystarczające dla JS/TS/Python/CSS/HTML.
- **Archiwum kroków i `recall(query)`**: pełne wyniki narzędzi z całego zadania, przeszukiwane na żądanie; to, co zostało streszczone, nie musi wracać do każdego zapytania.
- **Kompaktowanie przez Context keeper**: gdy zbierze się 14 tur, starsze są streszczane przez tani model z roli `context_keeper` (stały JSON: cel, zrobione, decyzje, pliki, otwarte, fakty dosłownie), ostatnie 6 tur zostaje bez zmian, streszczenie jest narastające (do 7000 znaków). Model pomocniczy jest rozliczany w tym samym budżecie zadania po własnym cenniku (`MeteredEngine.allow_model`). Gdy go brak lub zawiedzie — deterministyczne notatki.
- **Pamięć projektu** (`agent/memory.py`): do 6000 znaków na projekt (lub wątek), w prompcie systemowym każdego przebiegu; agent dopisuje trwałe fakty narzędziem `save_memory` (bez duplikatów, najstarsze notatki agenta wypadają pierwsze); edytor w Modes & limits → Project memory; API `GET/PUT /api/projects/{id}/memory`.
- Nie zrobiono: panel kontekstu z przypinaniem elementów (wymaga modelu wątku w UI), jawne znaczniki cache promptów dla Claude (prefiks jest stabilny, więc działa cache niejawny tam, gdzie dostawca go ma).

## Etap D — podagenci (zrobione)

- Narzędzie `delegate(role, goal, context, images)` (`agent/subagents.py`): podagent dostaje brief (cel + krótki kontekst), nie widzi historii, nie ma narzędzi (głębokość 1); najwyżej 6 zleceń na przebieg.
- `reviewer` (model z roli `reviewer`): diff względem stanu wyjściowego + polecenie → `{"verdict", "issues":[{file, problem, fix}], "summary"}`.
- `vision` (model z roli `vision`): zrzuty z ostatniego `check_project` albo obrazy referencyjne zadania → obserwacje, problemy, odpowiedź. Pozwala modelom bez obrazów (np. Kimi K2.7 Code) ocenić wygląd.
- `researcher`: jedno wyszukiwanie w sieci (istniejący silnik web research, `gpt-4o-mini` przez OpenAI lub gateway) z cytowanymi źródłami, z wycinkiem budżetu (do 25% pozostałego, max 0,05 USD kosztu dostawcy).
- Koszt podagentów jest w tym samym rekordzie kosztów zadania (`allow_model`, `absorb`), widoczny w Live jako `delegate <rola>`.

## Etap E — oceny i przejście (narzędzia gotowe, przebieg czeka na środki)

- Zestaw 8 zadań (`evals/suite.json`): nowa strona, mała edycja wizualna, poprawka błędu, dostępność formularza, tryb ciemny, interaktywna tabela, aplikacja React, zmiana w repozytorium Python z testami. Szybki zestaw: 4 zadania.
- Kryteria deterministyczne na zapisanych plikach i raporcie (istnienie pliku, treść, wyrażenia, liczba wystąpień, sukces, weryfikacja w sandboksie), z wagami; wynik 0–10. Stan wyjściowy każdego zadania daje < 7 pkt (test), poprawne rozwiązanie 10. To nie jest ocena estetyki — tę mogą dołożyć zrzuty i recenzent.
- `POST /api/evals` (najpierw pokazuje maksymalny koszt, start po potwierdzeniu), `POST /api/evals/{id}/advance` (otwarta strona uruchamia kolejne zadanie, gdy poprzednie się skończy — workspace jest jeden), `POST /api/evals/{id}/stop`. Każde zadanie to zwykły task z twardym budżetem (do 3 USD), więc obowiązują limity i dzienny limit konta. Projekty ocen są usuwane z listy projektów.
- Zakładka **Evaluations**: porównanie ostatniego przebiegu Codex vs Kaelia Agent (wynik, odsetek sukcesów, średni koszt i czas), tabela zadań z kryteriami.
- Przebieg Kaelia Agent (≥3 zadania) zapisuje ocenę modelu w roli Coding — pojawia się na karcie modelu jako „x/10” (wcześniej „Not rated”).

### Decyzja o domyślnym builderze
Po przebiegach obu builderów na pełnym zestawie: jeśli Kaelia Agent ma wynik ≥ Codex przy niższym koszcie — domyślny builder = agent, `web-builder` i `openjarvis-dev` do wycofania, Codex jako opcja. Do tego czasu domyślny pozostaje Codex.
