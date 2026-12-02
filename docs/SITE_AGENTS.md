# Kaelia site agents

Stan na 2026-12-02. Kod: `src/synvio/cloud/site_agents/`, widget `web/public/embed/kaelia-agent.js`, panel **Settings → Site agents**, testy `tests/test_site_agents.py`.

Kaelia osadzona na dowolnej stronie albo w panelu: rozmawia z odwiedzającym, widzi jego zdjęcia i **wykonuje akcje**, na które pozwolił właściciel (anulowanie zamówienia, zwrot, zmiana adresu, rezerwacja, zgłoszenie). To nie jest bot ze ścieżkami: model sam decyduje, jak pomóc i jakie akcje połączyć, a **serwer decyduje, co może się wykonać**.

## Spis

1. [Model bezpieczeństwa](#1-model-bezpieczeństwa)
2. [Pojęcia](#2-pojęcia)
3. [Podłączenie do strony](#3-podłączenie-do-strony)
4. [Akcje](#4-akcje)
5. [API](#5-api)
6. [Webhooki](#6-webhooki)
7. [Koszty i limity](#7-koszty-i-limity)
8. [Synvio](#8-synvio)
9. [Ograniczenia i dalsze kroki](#9-ograniczenia-i-dalsze-kroki)

## 1. Model bezpieczeństwa

Agent ma swobodę w tym, *jak* pomaga. To, *co* może zrobić, wymusza serwer, niezależnie od tego, co napisze model albo odwiedzający:

| Zasada | Jak działa |
| --- | --- |
| Tylko zadeklarowane akcje | Model widzi wyłącznie akcje z konfiguracji agenta. Argumenty są sprawdzane (typy, listy wartości, długości, zakresy), nieznane pola odrzucane. |
| Tożsamość wiąże parametry | `bind` (np. `customer_email ← identity.email`) jest zawsze brany z tożsamości potwierdzonej przez stronę. Model tego parametru nie widzi i nie może zmienić. |
| Polityka per akcja | `auto` (wykonaj), `confirm` (odwiedzający klika „Tak, wykonaj”), `approve` (zatwierdza zespół), `never`. |
| Limity kwot | `limit: {field, auto_max, max}`: powyżej `auto_max` zatwierdza zespół, powyżej `max` odmowa. |
| Akcje wymagające tożsamości | Akcje `write` domyślnie wymagają zalogowanego odwiedzającego. Anonimowy dostaje odmowę z wyjaśnieniem. |
| Bezpieczne wywołania | Tylko `https`, bez przekierowań, bez adresów prywatnych/loopback/link-local (brak dostępu do sieci wewnętrznych), limit czasu 15 s, odpowiedź do 200 KB, nagłówek `Idempotency-Key` przy akcjach `write`. |
| Sekrety | Szyfrowane (AES-GCM, klucz z `KAELIA_VAULT_KEY`), wstawiane tylko w nagłówki, nigdy w URL, nigdy do modelu ani do odpowiedzi API. |
| Minimalizacja danych | `result_fields` przycina odpowiedź API do potrzebnych pól, zanim zobaczy ją model. |
| Wstrzykiwanie poleceń | Wiadomości i wyniki narzędzi są danymi, nie instrukcjami (reguły platformy w prompcie). Niezależnie od tego żadna instrukcja nie omija polityk, bo wymusza je kod. |
| Dziennik | Każda wykonana, odrzucona lub zatwierdzona akcja: kto, co, z jakimi argumentami, wynik. |
| Dozwolone strony | Klucz publiczny działa tylko z domen z `allowed_origins` (oraz z samej Kaelii, do testów). |

## 2. Pojęcia

| | |
| --- | --- |
| **Agent** | Konfiguracja: instrukcje, model (`auto` = rola **Site agents** w trybie routingu workspace'u), budżety, dozwolone strony, tożsamość, akcje, przekazanie do człowieka, wygląd. Należy do workspace'u. |
| **Klucz publiczny** `kpk_…` | W kodzie strony. Sam niczego nie autoryzuje poza rozpoczęciem rozmowy z dozwolonej domeny. |
| **Klucz serwerowy** `ksk_…` | Tylko na serwerze strony. Przekazuje tożsamość bezpośrednio, zatwierdza akcje, odpisuje po przekazaniu. Pokazywany raz. |
| **Sekret tożsamości** `kid_…` | Serwer strony podpisuje nim token zalogowanego użytkownika (JWT HS256). Pokazywany raz. |
| **Sekret webhooków** `kwh_…` | Podpis `X-Kaelia-Signature` na webhookach. Pokazywany raz. |
| **Token rozmowy** `kct_…` | Wydawany przy starcie rozmowy, ważny 12 h, tylko dla tej jednej rozmowy. |

## 3. Podłączenie do strony

### 3.1 Widget (jedna linijka)

```html
<script src="https://usekaelia.xyz/embed/kaelia-agent.js" data-agent="kpk_..." async></script>
```

Dodaj domenę strony w **Allowed sites**. Widget działa w Shadow DOM (style strony go nie psują), jest dostępny z klawiatury (Esc zamyka), na telefonie otwiera się na cały ekran, zmniejsza zdjęcia przed wysłaniem i pamięta rozmowę w karcie przeglądarki.

API w przeglądarce:

```js
KaeliaAgent.identify(token)                 // albo async () => token
KaeliaAgent.context({ page: location.pathname, cart_total: 189 })  // albo () => ({...}); wskazówki, nie uprawnienia
KaeliaAgent.open(); KaeliaAgent.send('Gdzie jest moja paczka?')
KaeliaAgent.on('action', e => console.log(e))   // ready, open, close, message, action, confirmation, approval, handoff, error
KaeliaAgent.reset()                          // po zalogowaniu/wylogowaniu
```

### 3.2 Zalogowany użytkownik (token tożsamości)

Strona podpisuje krótki token swoim sekretem tożsamości. Najprościej endpoint, który widget sam wywoła (`data-identity-endpoint="/api/kaelia-token"`, z ciasteczkami strony):

```js
// Node (np. Next.js route), biblioteka jsonwebtoken
import jwt from 'jsonwebtoken'
export async function GET(req) {
  const user = await currentUser(req)            // Twoja sesja
  if (!user) return Response.json({ token: null })
  const token = jwt.sign({ sub: user.id, email: user.email, name: user.name, aud: 'kpk_...' },
                         process.env.KAELIA_IDENTITY_SECRET, { algorithm: 'HS256', expiresIn: '1h' })
  return Response.json({ token })
}
```

```python
# Python (PyJWT)
token = jwt.encode({"sub": user.id, "email": user.email, "aud": "kpk_...", "exp": int(time.time()) + 3600},
                   os.environ["KAELIA_IDENTITY_SECRET"], algorithm="HS256")
```

Wymagania: `sub`, `aud` = klucz publiczny agenta, `exp` najwyżej 24 h. Do agenta trafiają tylko `sub` i claimy z `identity.claims` (domyślnie `email`, `name`).

### 3.3 Serwer–serwer (WhatsApp, Instagram, telefon, własny helpdesk, panel)

Każdy kanał, którego nie obsługuje widget, rozmawia z agentem przez API z kluczem serwerowym. Tożsamość podaje serwer, bo to on wie, kto pisze:

```bash
curl https://usekaelia.xyz/api/embed/v1/conversations \
  -H "Authorization: Bearer ksk_..." -H "Content-Type: application/json" \
  -d '{"agent":"kpk_...","channel":"whatsapp","identity":{"sub":"48600111222","email":"ana@example.com"}}'
# → {"conversation_id": "...", "token": "kct_...", "events": [...]}

curl https://usekaelia.xyz/api/embed/v1/conversations/<id>/messages \
  -H "Authorization: Bearer ksk_..." -d '{"text":"Anuluj zamówienie 1042"}'
```

Pole `context` w wiadomości (do 2000 znaków) przekazuje, na co patrzy rozmówca (strona, koszyk, otwarte zgłoszenie). Model dostaje je oznaczone jako niezweryfikowane: nie zmienia tożsamości ani nie omija zasad.

Odpowiedź zawiera nowe zdarzenia (`message`, `action`, `confirmation_required`, `approval_pending`, `handoff`) i ewentualną kartę `pending`. Serwer kanału pokazuje kartę po swojemu (np. przyciski WhatsApp) i wywołuje `/confirm`.

### 3.4 Panel wewnętrzny (pracownicy)

To samo co 3.2, z tożsamością pracownika (np. `sub`, `email`, `role`) i akcjami panelu. Polityka `confirm` daje wzorzec „plan → pracownik zatwierdza → wykonanie”.

## 4. Akcje

```json
{
  "name": "refund",
  "description": "Refund part of an order, e.g. for a damaged item.",
  "effect": "write",
  "input": {
    "order_number": {"type": "string", "max_length": 20},
    "amount": {"type": "number", "minimum": 0},
    "reason": {"type": "string", "max_length": 300}
  },
  "required": ["order_number", "amount", "reason"],
  "request": {
    "method": "POST",
    "url": "https://api.example.com/orders/{input.order_number}/refunds",
    "headers": {"Authorization": "Bearer {secret.STORE_API_KEY}"},
    "bind": {"customer_email": "identity.email"}
  },
  "policy": "confirm",
  "limit": {"field": "amount", "auto_max": 50, "max": 500},
  "preview": "Zwrot {input.amount} zł za zamówienie {input.order_number}",
  "result_fields": ["number", "refunded"]
}
```

- `body` (opcjonalnie): szablon JSON dla API o stałym kształcie, np. Synvio Commerce `{"tool": "order.find", "input": {"order_number": "{input.order_number}", "email": "{identity.email}"}}`. Tekst będący dokładnie jednym placeholderem zachowuje typ wartości, a niepodane opcjonalne wejście usuwa klucz. Bez sekretów w body.
- `url`: tylko `https`, placeholdery `{input.x}` / `{identity.x}` w ścieżce lub zapytaniu (kodowane), nigdy w hoście, `{secret.X}` tylko w nagłówkach.
- Body (lub query dla GET): wejścia modelu, których nie ma w URL, plus `bind` (nadpisuje wszystko o tej samej nazwie).
- `preview`: tekst karty potwierdzenia, generowany przez serwer z argumentów, więc model nie może wprowadzić odwiedzającego w błąd. Pisz go w języku klientów.
- Twoje API powinno samo sprawdzać, czy zasób należy do `customer_email` (agent zawsze go dołącza z tożsamości) i honorować `Idempotency-Key`.
- **Import z OpenAPI** (panel → Actions → Import from OpenAPI): wklej dokument OpenAPI 3 (JSON/YAML) albo jego adres `https`, a Kaelia przygotuje szkice akcji (GET = `auto`, reszta = `confirm`) do przejrzenia.
- **Test akcji** (przycisk *Test* przy akcji, `POST /api/site-agents/{id}/actions/{name}/test`): uruchamia zapisaną akcję z przykładowymi danymi, bez modelu i bez polityki. Pokazuje wysłane żądanie (bez nagłówków, bo zawierają sekrety) i dokładnie to, co zobaczyłby model. Zapisuje się w dzienniku jako `owner-test`.
- Wbudowane narzędzie `handoff_to_human` przekazuje rozmowę zespołowi (agent milknie do czasu `resume_agent`).

## 5. API

Właściciel (zalogowany w Kaelii, zakres workspace'u):

| | |
| --- | --- |
| `GET/POST /api/site-agents`, `GET /api/site-agents/template` | lista, utworzenie, przykład |
| `GET/PUT/DELETE /api/site-agents/{id}` | odczyt, zmiana, usunięcie |
| `POST /api/site-agents/{id}/keys` | nowe klucze (pokazywane raz) |
| `PUT/DELETE /api/site-agents/{id}/secrets/{NAME}` | sekrety (tylko zapis) |
| `GET /api/site-agents/{id}/conversations[/{cid}]`, `GET …/audit` | rozmowy, dziennik akcji |
| `POST /api/site-agents/{id}/conversations/{cid}/messages` | odpowiedź zespołu (`resume_agent`) |
| `GET /api/site-agents/approvals/pending`, `POST …/conversations/{cid}/decide` | zatwierdzenia |

Publiczne (`/api/embed/v1`, CORS bez ciasteczek):

| | Autoryzacja |
| --- | --- |
| `GET /agents/{kpk}` | Origin z listy |
| `POST /conversations` | `kpk` + Origin (+ `identity_token`) albo `ksk` + `identity` |
| `GET /conversations/{cid}?after=n` | `kct` albo `ksk` |
| `POST /conversations/{cid}/messages` | `kct` albo `ksk` |
| `POST /conversations/{cid}/confirm` | `kct` (tylko karty `confirm`) |
| `POST /conversations/{cid}/staff-messages` | `ksk` |
| `POST /approvals` | `ksk` |

Limity: 20 nowych rozmów / 10 min na klienta i agenta, 40 wiadomości / 10 min na rozmowę, do 3 zdjęć (PNG/JPEG/WebP, 1,5 MB).

## 6. Webhooki

Dostarczenia są zapisywane (panel → *Webhook deliveries*, `GET /api/site-agents/{id}/webhooks`), a przy błędzie 5xx lub braku połączenia jest jedna ponowna próba.

`handoff.webhook_url` dostaje `POST` przy przekazaniu (`type: "handoff"`, `summary`, `identity`) i przy prośbie o zatwierdzenie (`type: "approval_requested"`, `pending_id`, `action`, `arguments`, `preview`). Weryfikacja:

```js
const expected = 'sha256=' + crypto.createHmac('sha256', process.env.KAELIA_WEBHOOK_SECRET).update(rawBody).digest('hex')
if (!crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(req.headers['x-kaelia-signature']))) return 401
```

## 7. Koszty i limity

- Model: `auto` = rola **Site agents** (Balanced: Claude Haiku 5.5 → Gemini 3.8 Flash → Claude Sonnet 5.5; Economy: Gemini 3.1 Flash Lite…; Maximum: Sonnet/Opus). Ze zdjęciem i modelem bez obrazów: model z roli **Images & screenshots**, jeśli umie używać narzędzi.
- Rozliczenie: koszt dostawcy + opublikowana prowizja kategorii (`pricing.json`), w dziennym limicie workspace'u. Do tego budżet na rozmowę (domyślnie 0,10 USD) i dzienny agenta (5 USD); po wyczerpaniu agent grzecznie kończy i proponuje człowieka.
- Zmierzone lokalnie przez OpenRouter (Haiku 5.5): sprawdzenie zamówienia + anulowanie z potwierdzeniem: poniżej 0,001 USD (z prowizją) za całą rozmowę.

## 8. Synvio

Synvio (synviocore.xyz) jest pierwszym „klientem” tego samego silnika. Nic w rdzeniu nie zna Synvio: łączy się kluczami i webhookami jak każda inna strona.

| Element Synvio | Jak się łączy |
| --- | --- |
| **Commerce Gateway** (Shopify) | Akcje agenta = endpointy gatewaya, z szablonem `body` (`{"tool": "...", "input": {...}}`). Dziś odczyt (`order.find`, `fulfillment.status`, `inventory.check`) przez `POST /api/shopify/query` z nagłówkami `X-Synvio-Internal-Token: {secret.SYNVIO_INTERNAL_TOKEN}` i `X-Synvio-Organization-Id`. Do dodania w gatewayu: `order.cancel`, `refund.create`, `order.update_address`, `order.add_note`. Każda zwraca podgląd w trybie `dry_run`, jest idempotentna i sprawdza, czy zamówienie należy do `customer_email`. |
| **Flow, tryb „Agent”** (czat na stronie, Instagram, Messenger, WhatsApp) | Serwer Flow wywołuje API serwer–serwer z tożsamością z kanału (numer, profil, e-mail po weryfikacji) i tłumaczy zdarzenia na wiadomości kanału. Karty `confirm` to przyciski kanału. Na stronie Flow może też po prostu osadzić widget. |
| **Handoff do Workspace** | Webhook `handoff` tworzy lub aktualizuje zgłoszenie w Workspace (rozmowa, streszczenie, tożsamość). Odpowiedź pracownika wraca do klienta przez `staff-messages`. „Oddaj Kaelii” = `resume_agent: true`. |
| **Zatwierdzenia w Workspace** | Webhook `approval_requested` = zadanie w skrzynce z podglądem („Zwrot 80 zł za zamówienie 1042”). Decyzja → `POST /api/embed/v1/approvals` z kluczem serwerowym. |
| **Copilot pracownika w Workspace** | Osobny agent z tożsamością pracownika (`sub`, `email`, `role`, organizacja), a otwarte zgłoszenie i zamówienie idą w `context` i akcjami gatewaya oraz Workspace (przypisz, otaguj, zamknij, szkic odpowiedzi). Wszystkie akcje `write` z polityką `confirm`: pracownik pisze „anuluj to zamówienie i przeproś”, widzi plan i klika „Tak, wykonaj”. |
| **Rozliczenie** | Koszt modeli liczy Kaelia w workspace właściciela Synvio. Synvio może doliczać swoje stawki (np. za rozmowę z agentem) we własnym portfelu. |

Kolejność: (1) akcje zmieniające dane w Commerce Gateway, (2) Copilot pracownika w Workspace, bo pracownik zatwierdza, więc to najbezpieczniejszy pierwszy użytkownik, (3) tryb Agent we Flow z handoffem i zatwierdzeniami w Workspace, (4) głos.

## 9. Ograniczenia i dalsze kroki

- Adres w kodzie to `https://usekaelia.xyz` (kanoniczny). Nie używaj `app.usekaelia.xyz` ani `www`: przekierowują (308), a przeglądarki nie przepuszczają przekierowań w zapytaniach CORS, więc widget by nie działał.
- Wymagane w Vercelu: `KAELIA_VAULT_KEY` (32+ losowe znaki). Bez niego API agentów odpowiada 503. Zmiana klucza unieważnia zapisane sekrety i tokeny rozmów.
- Edytor akcji to JSON z importem OpenAPI i testem akcji. Następnie: kreator akcji w formularzu.
- Ochrona przed adresami prywatnymi sprawdza DNS przed wywołaniem. Pełna ochrona przed DNS rebinding wymaga przypięcia adresu IP w połączeniu (do zrobienia).
- Widget pobiera odpowiedzi po zakończeniu tury (bez strumieniowania) i odpytuje co 4 s tylko przy czekającym zatwierdzeniu lub po przekazaniu.
- Akcje po stronie przeglądarki (np. „wypełnij formularz”, „przejdź do strony”) oraz dźwięk i telefon: kolejne etapy.
- Rozmowy są przechowywane 30 dni (jak zadania). Eksport i usuwanie danych odwiedzających trzeba dołączyć do procesu z PLAN-KAELIA-3 §5.
