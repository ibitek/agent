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

## Etap C — kontekst i pamięć

- Model wątku (sekcja 8 projektu routingu): elementy z rozmiarem, przypinanie/wykluczanie, panel kontekstu w UI.
- Mapa repozytorium (tree-sitter): symbole i sygnatury zamiast listy plików dla dużych repozytoriów.
- Kompaktowanie przez `context_keeper` (tani model) ze stałym schematem i narzędziem `recall`.
- Pamięć projektu (cele, stos, konwencje) edytowalna przez właściciela.
- Cache promptów: stały prefiks; znacznik cache dla modeli z jawnym cache.

## Etap D — podagenci

- Narzędzie `delegate(role, brief, budget)`: `researcher` (wyszukiwanie z cytatami), `reviewer` (sprawdza diff względem polecenia), `vision`.
- Brief zamiast historii, wynik w stałym JSON, wydzielony budżet, głębokość 1, do 3 równolegle.

## Etap E — przejście i porządki

- Porównanie Kaelia Agent vs Codex na zestawie zadań (sekcja 11 projektu routingu): koszt, czas, jakość.
- Gdy agent jest lepszy lub równy: domyślny builder = agent; `web-builder` i `openjarvis-dev` do wycofania; Codex zostaje jako opcja.
- Streaming odpowiedzi i kroków do Live; wznawianie z pełnym stanem rozmowy (dziś: od zapisanych plików).
