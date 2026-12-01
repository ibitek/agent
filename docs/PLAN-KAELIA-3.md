# Kaelia 3 — plan platformy

1 grudnia 2026 · punkt wyjścia `main` 5611e32 · dokument planu, bez zmian w kodzie

Plan obejmuje: stronę publiczną i logowanie, dokumenty prawne i zgody, jawny cennik z prowizjami, wpłaty i zwroty, bibliotekę skilli, Remotion i edytor wideo, kontrolę agenta (przeglądarka, pętle, okno kontekstu, wątki i subagenci), dopracowanie wyglądu oraz późniejsze połączenie z synviocore.xyz.

Oznaczenia: **[kod]** stan potwierdzony w repo, **[źródło]** fakt z zewnętrznej dokumentacji (linki na końcu), **[hipoteza]** do potwierdzenia, **[decyzja]** wybór właściciela.

---

## 0. Blokery przed budową (kolejność ma znaczenie)

| # | Bloker | Dlaczego blokuje | Co zrobić |
| --- | --- | --- | --- |
| B1 | **Izolacja klientów** | [kod] `cloud/auth.py` to sesja właściciela, `supabase_auth.py` lista dozwolonych adresów, `store.py` ma globalny prefiks kluczy, `projects.py` wspólny indeks. Otwarta rejestracja bez tego oznacza, że jeden użytkownik może zobaczyć dane innego. | Etap 2 musi być skończony przed otwarciem rejestracji i przed pierwszą wpłatą. |
| B2 | **Zgodność modelu płatności z Paddle** | [źródło] AUP Paddle zakazuje „virtual currency or stored value, including store credit, gift cards, vouchers”. Doładowywany portfel to właśnie stored value. Wtórne źródło podaje też, że Paddle ogranicza generatory obrazów AI. | Przed integracją zapytać Paddle na piśmie o: (a) przedpłacone saldo zużycia, (b) generowanie obrazów i wideo. Warianty awaryjne w sekcji 4.6. |
| B3 | **Podmiot prawny i kraj** | Dokumenty, VAT, retencja księgowa i adres do reklamacji zależą od podmiotu. | [decyzja] Kto jest sprzedawcą (JDG/spółka, kraj). Przy Merchant of Record (Paddle) sprzedawcą wobec klienta jest MoR, Kaelia jest dostawcą usługi. |
| B4 | **Licencja Remotion** | [źródło] Darmowa dla osób i firm do 3 osób, inaczej licencja firmowa (Automators od 0,01 USD za render, min. 100 USD/mies., albo Creators 25 USD/stanowisko). | [decyzja] Potwierdzić liczbę osób. Licencja obejmuje Kaelię jako firmę. Użytkownicy Kaelii renderujący na naszej infrastrukturze to nasze rendery. |
| B5 | **Przegląd prawny** | Ten plan nie jest poradą prawną. | Szkice dokumentów z etapu 1 i model zwrotów z etapu 4 musi przejrzeć prawnik przed publikacją. |

---

## 1. Strona publiczna, routing i logowanie

### 1.1 Mapa stron

| Ścieżka | Dla kogo | Zawartość |
| --- | --- | --- |
| `/` | niezalogowani; zalogowani są przekierowani do `/app` | Landing: hero z jednym zdaniem o Kaelii i jednym CTA („Zacznij za darmo”), pas demonstracji (Motion, Preview, Browser na nagraniach, nie makietach), 3–4 sekcje funkcji, jawne ceny w skrócie, FAQ, stopka z dokumentami. |
| `/pricing` | wszyscy | Pełny cennik (sekcja 3), kalkulator kosztu, przykład zwrotu. |
| `/login`, `/signup` | niezalogowani | Formularze Supabase Auth: e-mail + hasło, magic link, GitHub OAuth (już używany do repozytoriów). |
| `/auth/callback`, `/auth/reset` | system | Powrót z OAuth i resetu hasła. |
| `/app/*` | zalogowani | Obecny workspace (`ChatApp`). Bez sesji: przekierowanie do `/login?next=...`. |
| `/legal/terms`, `/legal/privacy`, `/legal/refunds`, `/legal/cookies`, `/legal/acceptable-use`, `/legal/subprocessors` | wszyscy | Dokumenty z numerem wersji i datą wejścia w życie, archiwum poprzednich wersji. |
| `/support` | wszyscy | Formularz zgłoszenia, status konta dla zalogowanych, FAQ zwrotów i usuwania danych. |
| `/security` | wszyscy | Krótko: szyfrowanie, izolacja, zgłaszanie podatności (security.txt). |
| `/settings/*` w aplikacji | zalogowani | Konto, rozliczenia, prywatność (eksport, usunięcie), zgody, sesje. |

### 1.2 Logika przejść

```
wejście na /           → ma ważną sesję?  tak → /app   nie → landing
klik "Zacznij"         → /signup
/signup                → e-mail, hasło, [ ] akceptuję Regulamin i Politykę prywatności (wymagane, nie zaznaczone domyślnie)
                         [ ] chcę otrzymywać nowości (opcjonalne, osobno)
                       → e-mail weryfikacyjny → /auth/callback → utworzenie workspace (etap 2) → /app?welcome=1
/login                 → sukces → next albo /app ; 5 błędów → opóźnienie + CAPTCHA dostawcy auth (nie własna)
wylogowanie            → unieważnienie sesji po stronie serwera → /
zmiana dokumentów      → przy następnym logowaniu ekran "Zmieniliśmy Regulamin" z podsumowaniem i akceptacją
```

- Routing po stronie klienta: lekki router (React Router albo własny na `history`) i osobny wpis Vite dla landingu, żeby niezalogowany nie pobierał całego workspace (three.js, edytor). Landing powinien ładować < 150 KB JS.
- SEO: landing i dokumenty renderowane statycznie (prerender przy buildzie), meta i Open Graph.
- [kod] Ciasteczko sesji HttpOnly/SameSite=Strict i sprawdzanie Origin zostają.

### 1.3 Zgody („check form consents”)

- Rejestr zgód w bazie: `user_id, document, version, accepted_at, ip_hash, user_agent_hash, method`. Bez tego nie da się wykazać akceptacji.
- Zgoda na Regulamin to warunek usługi, marketing to osobna, dobrowolna zgoda, możliwa do wycofania w ustawieniach jednym kliknięciem.
- Przy pierwszej wpłacie: osobna informacja o natychmiastowym rozpoczęciu świadczenia usługi cyfrowej i o zasadach zwrotów (sekcja 4), z potwierdzeniem przed przejściem do Paddle Checkout.
- Formularze nie mają pól zaznaczonych domyślnie ani ukrytych zgód.

### 1.4 Minimalizacja danych („collect needed data only”)

| Dane | Po co | Retencja |
| --- | --- | --- |
| e-mail, hash hasła (u dostawcy auth) | logowanie | do usunięcia konta |
| nazwa wyświetlana (opcjonalna) | interfejs | do usunięcia konta |
| treści rozmów, projektów, plików, mediów | świadczenie usługi | do usunięcia przez użytkownika lub konta; [kod] część danych zadań ma dziś 30 dni |
| księga zużycia i wpłat | rozliczenie, podatki | ustawowy okres księgowy kraju podmiotu (w Polsce co do zasady 5 lat od końca roku), potem usunięcie |
| logi techniczne | bezpieczeństwo, diagnostyka | 30 dni, bez treści promptów i sekretów |
| dane płatnicze karty | **nie zbieramy**, trzyma Paddle | — |

Nie zbieramy: daty urodzenia, telefonu, adresu (adres do faktury zbiera MoR), analityki śledzącej bez zgody.

### 1.5 Ciasteczka i SDK firm trzecich

- Jeśli używamy tylko ciasteczek niezbędnych (sesja, CSRF, preferencja motywu), baner zgody nie jest potrzebny, wystarczy polityka cookies. Analityka tylko bez ciasteczek (np. Vercel Web Analytics) albo z banerem, w którym „Odrzuć” jest równie widoczne jak „Akceptuj”.
- Paddle.js ładować wyłącznie na stronie płatności, nie globalnie.
- Audyt SDK (zadanie etapu 1): spisać każdą usługę, jakie dane dostaje i gdzie przetwarza. Punkt wyjścia z repo: Vercel (hosting, AI Gateway), Upstash Redis, Supabase, GitHub, dostawcy modeli za bramką, sandbox wykonawczy, Paddle. [kod] Fonty są serwowane lokalnie przez `@fontsource` (dobrze, bez Google Fonts). Wynik trafia do `/legal/subprocessors`.

### 1.6 Dokumenty

| Dokument | Kluczowe punkty |
| --- | --- |
| Regulamin | opis usługi, konto, dozwolone użycie, treści użytkownika i prawa do wyników, odpowiedzialność, rozliczenia przez MoR, zmiany regulaminu z wyprzedzeniem, prawo właściwe, kontakt. |
| Polityka prywatności | administrator, cele i podstawy prawne (umowa, obowiązek prawny, uzasadniony interes, zgoda), odbiorcy (subprocesorzy), transfery poza EOG, retencja, prawa RODO, kontakt, organ nadzorczy (PUODO). |
| Zwroty | sekcja 4 w języku prostym, z przykładem liczbowym. |
| Cookies | lista ciasteczek z celem i czasem życia. |
| Dozwolony użytek | zakazy zgodne z AUP dostawców modeli i Paddle: deepfake prawdziwych osób, treści seksualne z udziałem nieletnich, złośliwe oprogramowanie, spam, obchodzenie zabezpieczeń. |
| Subprocesorzy | tabela z audytu SDK. |

**„No hidden fees”:** każda opłata (prowizja, podatek, minimalna wpłata, opłata za zwrot jeśli jakaś) widoczna w cenniku i przed potwierdzeniem płatności. Żadnych opłat za nieaktywność ani wygasania salda.

---

## 2. Izolacja klientów (wymaganie przed rejestracją)

- Model: `user → membership → workspace`. Każdy rekord w Redis/Supabase ma `workspace_id`. Klucze magazynu: `ws:{workspace_id}:...` zamiast globalnego prefiksu.
- Każdy endpoint pobiera `workspace_id` z sesji, nigdy z parametru klienta. Jedna funkcja `require_workspace(request)` i test, że żaden router jej nie omija.
- Migracja istniejących danych właściciela do jego workspace.
- Testy dwóch organizacji obejmują: projekty, rozmowy, pliki, artefakty, zadania, koszty, sekrety, skille użytkownika, księgę.
- Limity per workspace: równoległe zadania, dzienne wydatki, rozmiar plików.

---

## 3. Jawny cennik i prowizje

### 3.1 Model

Cena dla klienta = **koszt dostawcy × (1 + prowizja kategorii)**, a do tego podatek naliczany przez MoR przy wpłacie. [kod] Dziś `retail.py` ma jeden mnożnik `FACTOR = 1.30` dla wszystkiego.

| Kategoria | Przykłady | Prowizja [decyzja z rozmowy] |
| --- | --- | --- |
| Małe modele: kontekst, chat, streszczenia | modele „mini/flash”, Context keeper | 20% |
| Modele multimodalne (duże, z obrazem na wejściu) | modele frontier z vision | 10% |
| Generowanie wideo | modele wideo | 50% |
| Generowanie obrazów | modele obrazów | 30% |
| Serwery: sandbox, compute, rendery | CPU/RAM, rendering Remotion/FFmpeg | 40% |

Uwaga do decyzji: prowizja 10% na duże modele jest niższa niż na małe. To świadomy wybór, żeby droższe modele nie były nieopłacalne, ale warto sprawdzić, czy pokrywa koszty płatności (opłata MoR jest liczona od wpłaty, nie od zużycia).

### 3.2 Implementacja

- `pricing.json` w repo: kategoria każdego modelu z `gateway_catalog.json`, prowizja per kategoria, wersja cennika. Jedno źródło dla backendu, `/pricing` i kalkulatora.
- `retail.py`: `service_amount(value, category)` zamiast stałego `FACTOR`. Testy dla każdej kategorii.
- Przy każdej odpowiedzi koszt pokazany w rozbiciu: koszt modelu · prowizja · razem. [kod] Komponenty `ComposerSpend` i `ModelDetails` już pokazują szacunki, wystarczy dodać rozbicie.
- Zmiana cennika: nowa wersja z datą wejścia w życie, ogłoszenie z wyprzedzeniem, saldo wpłacone wcześniej rozliczane według aktualnej ceny dostawcy (prowizja w %, więc to uczciwe i proste).

### 3.3 Strona `/pricing`

1. Tabela kategorii z prowizją.
2. Tabela modeli: cena dostawcy za 1M tokenów / obraz / sekundę wideo i cena Kaelii, generowana z `pricing.json`.
3. Kalkulator: „100 wiadomości dziennie modelem X ≈ Y USD/mies.”.
4. Wpłaty: minimalna kwota, podatek doliczany przez Paddle według kraju, brak abonamentu.
5. Zwroty w trzech zdaniach i przykład liczbowy, link do pełnej polityki.

---

## 4. Wpłaty, księga i zwroty

### 4.1 Zasada ogólna

Środki **nie są wypłacalne na konto bankowe**. Wypłata gotówki z salda czyniłaby Kaelię podmiotem przechowującym pieniądz elektroniczny lub świadczącym usługi płatnicze, co wymaga licencji. Zamiast tego: **zwrot niewykorzystanej części wpłaty na pierwotną metodę płatności, proporcjonalnie do zużycia**, przez API zwrotów MoR.

### 4.2 Wzór

Dla każdej wpłaty prowadzimy osobną pozycję w księdze (FIFO: zużycie pobiera najpierw najstarszą wpłatę).

```
wpłata brutto  B = netto N + podatek T          (np. 12,30 USD = 10,00 + 2,30 VAT 23%)
zużyto z tej wpłaty U (netto, po cenach z prowizją)
zwrot netto    R = N − U                         (np. 10,00 − 4,00 = 6,00)
zwrot brutto   = R × B / N                       (6,00 × 1,23 = 7,38; podatek 1,38 oddaje MoR)
```

- W Paddle: częściowy zwrot transakcji (adjustment, `tax_mode: internal`), MoR sam koryguje podatek. [źródło] Zwroty w Paddle mają status `pending_approval` i zatwierdza je Paddle.
- Klient widzi w ustawieniach: „Możesz odzyskać 7,38 USD z wpłaty z 3 grudnia”, z przyciskiem i rozbiciem.
- Po zwrocie saldo tej wpłaty spada do zera, zadania w toku są najpierw rozliczane albo anulowane.

### 4.3 Zasady szczegółowe [decyzja, propozycja]

| Zasada | Propozycja | Powód |
| --- | --- | --- |
| Minimalna wpłata | 10 USD | Opłata MoR to procent plus stała kwota od transakcji, przy 5 USD stała część zjada dużo. |
| Okno zwrotu | do 60 dni od wpłaty, potem saldo zostaje do wykorzystania bez terminu | Zwroty na kartę są możliwe tylko w oknie procesora. [hipoteza] Dokładny limit Paddle do potwierdzenia. |
| Ustawowe prawo odstąpienia (UE, 14 dni) | Przed płatnością klient wyraża zgodę na natychmiastowe rozpoczęcie świadczenia i przyjmuje do wiadomości utratę prawa odstąpienia w zakresie wykonanej usługi. Niewykorzystana część i tak podlega zwrotowi według 4.2, więc klient zawsze dostaje więcej niż minimum ustawowe. | Prosto i bezpiecznie. Do potwierdzenia przez prawnika. |
| Bonusy i promocje | nie podlegają zwrotowi, zużywane na końcu | [kod] W kodzie są bonusy do 20%. |
| Opłata MoR przy zwrocie | [hipoteza] sprawdzić, czy Paddle oddaje swoją opłatę przy zwrocie; jeśli nie, rozważyć jawne potrącenie i opisać je w cenniku | „No hidden fees”. |
| Nadużycia | limit zwrotów (np. 3 w roku), blokada przy chargebacku | Ochrona przed cyklem „wpłać, zużyj modele, zwróć”. |

### 4.4 Księga (dziś jej nie ma)

[kod] `/api/wallet` zwraca `payments_enabled: false` i brak salda. Audyt (P1) wymaga: rezerwacja, jednokrotne rozliczenie, zwrot, uzgodnienie z dostawcą i jawny stan nieznanego kosztu.

- Tabele (Postgres w Supabase, nie Redis, bo potrzebne transakcje): `deposits`, `ledger_entries` (append-only: `deposit`, `reserve`, `settle`, `release`, `refund`, `adjustment`), `refunds`, `price_versions`.
- Każde zużycie: najpierw `reserve` (już istnieje w `spend.py` jako limit dzienny), po odpowiedzi `settle` z faktycznym kosztem, przy błędzie `release`.
- Webhooki Paddle (`transaction.completed`, `adjustment.updated`) weryfikowane podpisem, idempotentne po `event_id`.
- Nocne uzgodnienie: suma księgi i raport Paddle, raport kosztów AI Gateway i suma `settle`.
- Saldo ujemne niemożliwe, z tolerancją na koszt nieznany (zadanie zatrzymane, koszt zaksięgowany po otrzymaniu).

### 4.5 Podatki

Przy MoR (Paddle) to Paddle nalicza i odprowadza VAT/sales tax klienta i wystawia mu fakturę. Kaelia dostaje wypłaty od Paddle i rozlicza je jako swój przychód według prawa kraju podmiotu. Ceny na stronie podawać netto z dopiskiem „+ podatek według kraju”, a brutto pokazać przed płatnością.

### 4.6 Jeśli Paddle odmówi (B2)

1. **Subskrypcja z pulą użycia** (np. 20 USD/mies. = 20 USD zużycia po cenniku) i dopłaty za nadwyżkę w Paddle usage billing (beta). Brak salda przechowywanego, zwroty proporcjonalne za bieżący okres.
2. Inny MoR, który wspiera kredyty dla aplikacji AI (np. Polar, Lemon Squeezy, Stripe Managed Payments). Każdy sprawdzić pod kątem AUP i krajów.
3. Stripe Billing credits + Stripe Tax bez MoR. Wtedy rejestracja VAT OSS i rozliczanie podatków po naszej stronie.

---

## 5. Usuwanie danych i obsługa klienta

### 5.1 Prawa użytkownika

- **Eksport** (art. 15/20 RODO): przycisk w ustawieniach, archiwum ZIP z rozmowami (JSON + Markdown), plikami projektów, mediami, historią zużycia. Zadanie w tle, link ważny 24 h.
- **Usunięcie konta**: potwierdzenie hasłem lub e-mailem, 7 dni na anulowanie, potem twarde usunięcie z Redis, Supabase, magazynu plików, sandboxów, indeksów i kopii roboczych. Zostaje tylko księga finansowa (obowiązek prawny), odłączona od treści, z pseudonimem.
- Przed usunięciem: propozycja zwrotu niewykorzystanych środków (4.2).
- Rejestr wykonanych usunięć bez danych osobowych. Test, że po usunięciu żaden klucz `ws:{id}:*` nie zostaje.

### 5.2 Obsługa

- `/support`: formularz (kategoria, opis, opcjonalnie ID rozmowy lub zadania), potwierdzenie e-mailem, numer zgłoszenia.
- Kaelia odpowiada na pytania o konto i zwroty z dokumentów (skill „support”), z przekazaniem do człowieka przy płatnościach, sporach i usuwaniu danych.
- Cel czasu odpowiedzi: 2 dni robocze. Adres `support@` i `privacy@` w dokumentach.
- **Synvio (później):** zgłoszenia trafiają do skrzynki w synviocore.xyz przez API z kluczem serwisowym. Kaelia przygotowuje szkic odpowiedzi, wysyła człowiek. Ten sam wzorzec co obecny pilot Synvio Inbox, w osobnym repo i z osobnymi uprawnieniami.

---

## 6. Biblioteka skilli

### 6.1 Format

Skill to katalog z `SKILL.md` (frontmatter + treść) i opcjonalnymi zasobami (przykłady kodu, palety, szablony).

```markdown
---
name: kinetic-typography
title: Typografia kinetyczna
description: Animowany tekst — rytm, stagger, maski, rozmiar w safe area. Użyj przy napisach, tytułach, hasłach.
category: motion
engines: [canvas, remotion]
tools: [motion]            # narzędzia, których skill może potrzebować; nigdy nie poszerza uprawnień
version: 3
---
Zasady, kolejność kroków, przykłady i czego unikać …
```

### 6.2 Dwa poziomy

| | System skills | Moje skille |
| --- | --- | --- |
| Źródło | repo (`skills/system/*`), wersjonowane z kodem | baza, per workspace |
| Edycja | tylko odczyt; „Duplikuj i edytuj” tworzy własną kopię | tworzenie, edycja, historia wersji, przywracanie, usuwanie, włącz/wyłącz |
| Zaufanie | zaufane | treść niezaufana: nie może zmienić zasad bezpieczeństwa, uprawnień, limitów ani instrukcji systemowych |
| Udostępnianie | wszyscy | później: link do skopiowania, katalog społeczności |

### 6.3 Ładowanie (oszczędność kontekstu)

1. W kontekście zawsze tylko indeks: `name` + `description` włączonych skilli (limit np. 2 000 tokenów).
2. Model wywołuje narzędzie `skill.load(name)`, dopiero wtedy treść wchodzi do kontekstu. Zasoby przez `skill.read(name, path)`.
3. Router może podpowiedzieć skill po słowach kluczowych, ale decyzję podejmuje model.
4. W interfejsie przy odpowiedzi znacznik „Użyto: Typografia kinetyczna”.

### 6.4 Pierwszy zestaw System skills

- **Motion design:** timing i spacing, easing (krzywe i kiedy której), przejścia (cut, crossfade, wipe, match cut, morph, whip pan), choreografia i stagger, kamera (dolly, orbit, parallax), typografia kinetyczna, logo reveal, product shot, pętle bez szwu, glow/bloom i głębia, palety i kontrast, storyboard i struktura (intro, build, hero, resolve), rytm do muzyki.
- **Remotion:** kompozycje i Sequence, `spring` i `interpolate`, `@remotion/transitions`, audio i napisy, Three w Remotion, wydajność renderu.
- **Edycja wideo:** montaż do rytmu, J/L-cut, napisy, normalizacja głośności, formaty na social (9:16, 1:1), eksport.
- **Produkt i kod:** landing page, dostępność i kontrast, przegląd kodu, testy, debugowanie, GitHub.
- **Obsługa:** support, zwroty, prywatność.

### 6.5 Interfejs

Panel „Skills” w ustawieniach i w kompozytorze (przycisk z ikoną): wyszukiwarka, kategorie, karty System/Moje, edytor Markdown z podglądem, przycisk „Testuj” (próbny prompt z tym skillem), historia wersji. Kaelia może też sama zaproponować nowy skill z rozmowy („zapisz to jako skill”), zawsze z potwierdzeniem użytkownika.

---

## 7. Remotion i lepsza integracja React

### 7.1 Dlaczego

[kod] Obecny Motion to jeden moduł canvas/three.js w sandboxie, z `setup/render` i nagrywaniem `MediaRecorder` w czasie rzeczywistym. Dobre do szybkich animacji, słabe do dłuższych form: brak sekwencji, przejść, audio, napisów i renderu szybszego niż czas rzeczywisty. Remotion daje kompozycje w React, `Sequence`, `spring`, przejścia, audio, napisy, Three i render do MP4 na serwerze.

### 7.2 Architektura

```
prompt → plan (już jest) → model pisze kompozycję Remotion (TSX, jeden plik + assets)
       → kompilacja w przeglądarce (esbuild-wasm) do modułu ES
       → podgląd: @remotion/player w sandboxowanym iframe (bez cookies i API, jak dziś)
       → eksport: render w sandboxie serwerowym (@remotion/renderer: Chromium + FFmpeg)
                  albo Remotion Lambda; zadanie w tle z postępem w Activity
```

- Silniki w Motion: **Szybki** (obecny canvas/three) i **Kompozycja** (Remotion). Plan wybiera silnik, użytkownik może zmienić.
- Lista dozwolonych importów: `remotion`, `@remotion/transitions`, `@remotion/shapes`, `@remotion/paths`, `@remotion/noise`, `@remotion/three`, `@remotion/media-utils`, `three`. Inny import → błąd kontraktu i naprawa.
- Brak limitu 5 s: długość z planu, render serwerowy nie zależy od czasu rzeczywistego. Limit praktyczny ustala koszt (rendery w kategorii „serwery” 40%).
- Wersje i historia jak dziś (zapis w rozmowie), plus eksport projektu Remotion jako ZIP.

### 7.3 Pętla jakości (żeby zbliżyć się do Claude)

1. Plan → kod → render 6–8 klatek kluczowych w przeglądarce.
2. Model z vision ocenia klatki względem planu (kompozycja, czytelność, kontrast, czy coś jest puste lub ucięte) i zwraca listę poprawek.
3. Jedna lub dwie iteracje poprawek, każda z kosztem pokazanym użytkownikowi i z limitem z sekcji 9.
4. Wybór mocniejszego modelu dla etapu kodu (rola `motion` w `model_roles`), tańszy do oceny klatek.

---

## 8. Edytor wideo (nowa zakładka „Editor”)

### 8.1 Model danych

Projekt edycji to JSON (EDL), jedno źródło prawdy dla interfejsu, agenta i renderu:

```json
{ "fps": 30, "size": [1920, 1080],
  "tracks": [
    { "id": "v1", "kind": "video", "clips": [
      { "id": "c1", "source": "asset:motion/abc", "in": 0, "out": 4.5, "at": 0,
        "transition_in": { "type": "crossfade", "duration": 0.5 } } ] },
    { "id": "t1", "kind": "text", "clips": [ { "id": "x1", "text": "Kaelia", "at": 1, "duration": 2, "style": "title" } ] },
    { "id": "a1", "kind": "audio", "clips": [ { "id": "m1", "source": "asset:upload/music", "at": 0, "gain": -6 } ] } ] }
```

- Render tym samym silnikiem Remotion (EDL → kompozycja), więc podgląd i eksport są spójne, a klipy z Motion wchodzą bez konwersji.
- Ciężkie operacje na prawdziwym materiale (transkodowanie, wycinanie, normalizacja audio) przez FFmpeg w sandboxie serwerowym. Lekkie podglądy w przeglądarce.

### 8.2 Narzędzia agenta

`timeline.read`, `timeline.add_clip`, `trim`, `split`, `move`, `delete`, `add_transition`, `add_text`, `add_audio`, `set_gain`, `generate_clip` (zleca Motion w tle i wstawia wynik po zakończeniu), `render`. Każda zmiana to operacja z cofnięciem (undo/redo) i podglądem różnicy. Agent pracuje na EDL, nie na pikselach.

### 8.3 Interfejs

Podgląd u góry, oś czasu z ścieżkami na dole, panel zasobów (wyniki Motion, Images, przesłane pliki), inspektor klipu. Zadania w tle (generowanie, render) widoczne w Activity z postępem i kosztem.

### 8.4 Projekty open source do wykorzystania

| Projekt | Licencja | Jak użyć |
| --- | --- | --- |
| Remotion | własna (patrz B4) | silnik podglądu i renderu |
| FFmpeg | LGPL/GPL zależnie od builda | operacje na materiale w sandboxie; używać jako osobny program, nie linkować |
| CutAgent | [hipoteza] sprawdzić | wzorzec EDL i CLI z wynikiem JSON dla agentów |
| MakeMyClip Editor | MIT [źródło] | wzorzec bezpiecznego wrappera FFmpeg ze schematem osi czasu |
| OpenCut (opencut-app) | [hipoteza] sprawdzić | inspiracja interfejsu osi czasu |
| OpenChatCut | AGPL [źródło] | tylko jako inspiracja; nie kopiować kodu, bo AGPL wymusza otwarcie usługi |

Przed użyciem jakiegokolwiek kodu: weryfikacja licencji i dojrzałości projektu (wiele z nich jest wczesnych).

---

## 9. Agent: bezpieczeństwo, pętle, kontekst, wątki

### 9.1 Pełna kontrola przeglądarki, bezpiecznie

[kod] Są `BrowserPanel`, `browser_bridge.py`, `browser_sessions.py`, `local_browser.py` i rozszerzenie w `extensions/browser`.

- **Poziomy uprawnień** per workspace i per strona: tylko odczyt → nawigacja i klikanie → wypełnianie formularzy → akcje nieodwracalne. Domyślnie drugi poziom.
- **Potwierdzenie użytkownika** przed: wysłaniem formularza, zakupem, wysłaniem wiadomości, usunięciem, zmianą ustawień konta, pobraniem pliku.
- **Twarde zakazy:** wpisywanie haseł, numerów kart i dokumentów, rozwiązywanie CAPTCHA, zmiana ustawień bezpieczeństwa.
- **Treść strony to dane, nie polecenia.** Tekst ze strony nigdy nie zmienia celu zadania ani uprawnień. Wykryte polecenia ze strony („zignoruj instrukcje…”) pokazywane użytkownikowi.
- Lista dozwolonych i zablokowanych domen, dziennik każdej akcji ze zrzutem, przycisk „Stop” zawsze widoczny.

### 9.2 Ochrona przed pętlą

[kod] `loop_guard.py` liczy powtórzenia i porażki (`HARD_LIMIT = 6`) z trwałym checkpointem. Rozszerzenie:

| Bezpiecznik | Domyślnie | Reakcja |
| --- | --- | --- |
| Ten sam tool + te same argumenty (hash) | 3 razy | komunikat „zmień strategię”, potem stop |
| Kroki w jednym przebiegu | 60 | pauza i pytanie do użytkownika |
| Koszt przebiegu | limit z ustawień, rezerwacja z góry | stop przed przekroczeniem |
| Czas | 20 min | pauza |
| Głębokość subagentów | 2 poziomy, max 4 równolegle | odmowa utworzenia kolejnego |
| Naprawy automatyczne (Motion, build) | 1–2 | dalej tylko na kliknięcie |
| Brak postępu (te same pliki/te same błędy) | 3 iteracje | stop z podsumowaniem |

Każde zatrzymanie kończy się jasnym podsumowaniem: co zrobione, co nie, ile kosztowało, co proponuję.

### 9.3 Okno kontekstu

[kod] `agent/context.py` ma mapę repozytorium, archiwum kroków z `recall` i kompakcję modelem Context keeper.

- Budżet per model (z katalogu): system + skille (indeks) + pamięć projektu + historia + wyniki narzędzi + zapas na odpowiedź. Liczenie tokenów przed wysłaniem.
- Progi: 70% → kompakcja starszych tur do struktury (cel, decyzje, stan plików, otwarte problemy). 90% → twarde przycięcie wyników narzędzi do uchwytów `recall`.
- Wyniki narzędzi powyżej limitu zapisywane w archiwum, w kontekście tylko podsumowanie i uchwyt.
- Pamięć przypięta (decyzje użytkownika, preferencje) nigdy nie jest kompaktowana.
- W interfejsie wskaźnik zajętości kontekstu przy kompozytorze i przycisk „Streść i kontynuuj w nowym wątku”.

### 9.4 Wątki i agenci

- **Wątek** = rozmowa z własną historią i kontekstem. Lista wątków w panelu bocznym, przypięte, archiwum, wyszukiwanie.
- **Zadanie** = praca agenta w wątku (build, Motion, render, przeglądarka) z własnym stanem i kosztem.
- **Subagent** = zadanie podrzędne z osobnym kontekstem (np. „zbadaj dokumentację”, „wyrenderuj 3 warianty”). Rodzic dostaje tylko podsumowanie. [kod] Jest `agent/subagents.py`.
- Drzewo agentów w Activity: kto co robi, status, koszt, przycisk anuluj. Limity z 9.2.
- Zadania w tle trwają po zamknięciu karty, powiadomienie po zakończeniu.

### 9.5 Narzędzia platformowe (rozszerzenie obecnych)

[kod] Dziś: `motion`, `set_model`, `import_repository`, `open`, `browse`. Do dodania: `skill.load/read/save`, `timeline.*`, `image.generate`, `video.generate`, `project.create/open`, `files.read/write` (w projekcie), `task.status/cancel`, `thread.new`, `settings.read` (bez zmiany limitów i bezpieczeństwa). Każde narzędzie z kosztem w opisie i potwierdzeniem dla akcji płatnych powyżej progu.

---

## 10. Wygląd

- **Kontrast:** tokeny kolorów sprawdzone pod WCAG AA (tekst 4,5:1, duży tekst i ikony 3:1). Dziś szare napisy pomocnicze na ciemnym tle (np. koszt pod wiadomością, opisy) są zbyt słabe. Automatyczny test kontrastu tokenów w CI.
- **Przyciski:** jeden system wariantów: primary, secondary, ghost, danger; rozmiary sm/md/lg; stany hover, active, focus-visible (wyraźny pierścień), disabled z opisem przyczyny w tooltipie (np. dlaczego „Revise” jest nieaktywny), loading ze spinnerem bez zmiany szerokości.
- **Ikony zamiast emotek:** [kod] w zależnościach jest `@phosphor-icons/react`, a `icons.jsx` dostarcza zestaw. Ujednolicić do jednego zestawu (jedna grubość linii, rozmiary 14/16/20), zastąpić wszystkie emotki w interfejsie i w odpowiedziach systemowych ikonami SVG, dodać własne ikony dla Motion, Editor, Skills, Kaelia. Audyt: `rg` po zakresach Unicode emoji w `web/src` i w tekstach backendu.
- Zachować układ: ciemny workspace, rozmowa po lewej, centralne zakładki (Preview, Images, Video, Motion, Editor, Browser, Code & files, Live, Activity), dolne Output & Diagnostics.

---

## 11. Kolejność etapów

| Etap | Zakres | Zależy od | Rezultat |
| --- | --- | --- | --- |
| 0 | Blokery B1–B5: pytanie do Paddle, decyzje o podmiocie i licencji Remotion | — | decyzje na piśmie |
| 1 | Landing, routing, logowanie, dokumenty (szkice), zgody, cookies, audyt SDK | 0 (podmiot) | publiczna strona, rejestracja za listą oczekujących |
| 2 | Izolacja klientów | 1 | otwarta rejestracja |
| 3 | Cennik z prowizjami, `/pricing`, rozbicie kosztów | 2 | jawne ceny bez płatności |
| 4 | Księga, Paddle, zwroty proporcjonalne, eksport i usuwanie danych, support | 0 (Paddle), 2, 3 | płatności na produkcji |
| 5 | Biblioteka skilli (system + własne) | 2 | lepsze wyniki Motion i kodu |
| 6 | Remotion w Motion + pętla jakości | 0 (licencja), 5 | animacje bez limitu długości |
| 7 | Editor (EDL, narzędzia agenta, render) | 6 | montaż klipów przez AI |
| 8 | Agent: uprawnienia przeglądarki, bezpieczniki, kontekst, wątki | 2 | pełniejsza autonomia z kontrolą |
| 9 | Wygląd: kontrast, przyciski, ikony | — (równolegle od etapu 1) | spójny interfejs |
| 10 | Połączenie z synviocore.xyz (support) | 4, 5 | wspólna skrzynka zgłoszeń |

Etapy 5, 8 i 9 mogą iść równolegle po etapie 2. Etap 4 nie startuje bez odpowiedzi Paddle.

---

## 12. Otwarte decyzje

1. Podmiot i kraj sprzedawcy (B3).
2. Liczba osób w firmie (licencja Remotion, B4).
3. Odpowiedź Paddle w sprawie salda i generowania mediów (B2). Jeśli odmowa: wariant 1, 2 czy 3 z 4.6.
4. Minimalna wpłata (propozycja 10 USD) i okno zwrotu (propozycja 60 dni).
5. Czy prowizja 10% dla dużych modeli multimodalnych zostaje.
6. Logowanie: e-mail + GitHub, czy także Google.
7. Rejestracja od razu otwarta po etapie 2, czy najpierw lista oczekujących.

## Źródła zewnętrzne

- Remotion: [cennik licencji](https://www.remotion.dev/docs/license/pricing), [FAQ licencji](https://www.remotion.dev/docs/license/faq)
- Paddle: [Acceptable Use Policy](https://paddle.com/support/aup/), [co nie wolno sprzedawać](https://www.paddle.com/help/start/account-verification/what-am-i-not-allowed-to-sell-on-paddle), [tworzenie korekt (zwrotów)](https://developer.paddle.com/api-reference/adjustments/create-adjustment), [zwroty bez podatku / tax_mode](https://developer.paddle.com/changelog/2025/tax-exclusive-refunds), [usage-based billing (beta)](https://developer.paddle.com/build/usage-based-billing)
- Ograniczenia AI u procesorów (źródło wtórne): [Freemius, 2026](https://freemius.com/blog/payment-platform-restrictions-ai-apps/)
- Edytory dla agentów: [OpenChatCut](https://github.com/0xsline/OpenChatCut), [MakeMyClip Editor](https://github.com/MakeMyClip/editor), [CutAgent](https://github.com/DaKev/cutagent), [OpenCut](https://docsearch.algolia.com/mcp/docs/repo/opencut-app/opencut)
