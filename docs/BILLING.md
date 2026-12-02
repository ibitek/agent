# Płatności Kaelia i Synvio

Stan na 2026-12-02. Kod: `src/synvio/cloud/billing/` (Kaelia), `lib/kaelia.js` (Synvio). Prawdziwe pieniądze jeszcze nie płyną: działają płatności testowe, a Stripe i Paddle włącza się kluczami.

## Kto płaci komu

```
Klient Synvio (sklep, zespół obsługi)
   └─ płaci w Synvio: portfel organizacji (billing_reserve/settle_v25)
        ├─ wiadomości, kanały, handoff (cennik Synvio)
        └─ Kaelia w Workspace: koszt tury u Kaelii × KAELIA_PRICE_MULTIPLIER   ← klient widzi tylko Synvio

Synvio (firma)
   └─ płaci Kaelii: workspace Synvio w Kaelii, tryb „postpaid” z limitem, miesięczne zestawienie → faktura

Klient Kaelii (agent na własnej stronie, praca w usekaelia.xyz)
   └─ płaci w Kaelii: saldo prepaid w Settings → Wallet (Stripe / Paddle, dziś: płatności testowe)
        ├─ czat, Motion, obrazy, wideo, sandboxy (opublikowana prowizja per kategoria)
        └─ agenci stron: każda rozmowa z odwiedzającym schodzi z salda właściciela agenta
```

Zasada: **rozlicza się tam, gdzie się korzysta**. Kto używa Kaelii w Synvio, nie potrzebuje konta w Kaelii, bo płaci Synvio. Kto osadza agenta na swojej stronie, płaci Kaelii.

## Kaelia: księga per workspace

- Jedna księga na workspace, w mikro-USD i w **cenach dla klienta** (koszt dostawcy + prowizja z `pricing.json`).
- `saldo = środki − zużycie − blokady`, gdzie środki to wpłaty, kredyty, korekty i zwroty.
- Każde płatne wywołanie już przechodzi przez `spend.reserve → settle / release` (czat, Motion, obrazy, wideo, sandboxy, agenci stron, Codex). Te funkcje wołają księgę, więc rozliczenie obejmuje wszystko w jednym miejscu.
- Rezerwacja przed wywołaniem i rozliczenie po nim to jeden skrypt Redis, więc dwa równoległe wywołania nie wydadzą tych samych środków.
- Wpłaty są idempotentne po identyfikatorze płatności u dostawcy, bo webhooki przychodzą więcej niż raz.

| Tryb konta | Dla kogo | Zachowanie przy `KAELIA_BILLING=enforce` |
| --- | --- | --- |
| `prepaid` | zwykli klienci (domyślnie) | wywołanie wymaga dostępnego salda, inaczej „Add funds” |
| `postpaid` | firmy z umową (Synvio) | saldo może spaść do `−credit_limit`, miesięczne zestawienie do faktury |
| `internal` | właściciel platformy | zapisywane, nigdy nieblokowane |

`KAELIA_BILLING`:
- `off`: bez księgi;
- **`observe`**: zapisuje zużycie, nic nie blokuje (domyślnie, obecny stan);
- `enforce`: egzekwuje.

Przy braku środków:
- w aplikacji pokazuje się komunikat jak przy dziennym limicie;
- odwiedzający agenta strony dostaje spokojną odpowiedź („I can't answer right now…”), a właściciel widzi powód w rozmowie.

## Dostawcy płatności

| | Stan | Uwagi |
| --- | --- | --- |
| `sandbox` | działa (domyślny) | `/billing/sandbox.html`: „płaci” bez pieniędzy, wpis oznaczony `test` |
| `stripe` | gotowy do włączenia | Checkout Session, webhook `checkout.session.completed` / `charge.refunded`, podpis `Stripe-Signature` |
| `paddle` | gotowy do włączenia | transakcja z ceną własną, webhook `transaction.completed` / `adjustment.updated`, podpis `Paddle-Signature`. Merchant of Record (podatki po stronie Paddle) |

Uznawana jest kwota **netto** (bez podatku). Id workspace'u jedzie w metadanych checkoutu i wraca w webhooku. Zwroty bez metadanych są dopasowywane po zapisanym checkoucie, a niedopasowane trafiają do `billing-unmatched` do ręcznego przejrzenia.

### Włączenie prawdziwych płatności
1. Wybierz dostawcę. Plan Kaelia 3 (B2) zaleca najpierw zapytać Paddle o przedpłacone saldo i generowanie mediów. Stripe jest alternatywą, ale bez Merchant of Record: VAT OSS po naszej stronie.
2. Zmienne w Vercelu (projekt `kaelia`):
   - Stripe: `KAELIA_PAYMENTS_PROVIDER=stripe`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`;
   - Paddle: `KAELIA_PAYMENTS_PROVIDER=paddle`, `PADDLE_API_KEY`, `PADDLE_WEBHOOK_SECRET`, `PADDLE_PRODUCT_ID` (produkt „Kaelia balance”), opcjonalnie `PADDLE_ENVIRONMENT=sandbox`.
3. Webhook u dostawcy: `https://usekaelia.xyz/api/billing/webhooks/stripe` albo `…/paddle`.
4. Test w trybie sandbox dostawcy, potem `KAELIA_BILLING=enforce`.
5. Przed publikacją: regulamin i polityka zwrotów (PLAN-KAELIA-3 §4), przegląd prawny.

## API

| | |
| --- | --- |
| `GET /api/billing` | saldo, tryb, dostawca, zużycie w miesiącu, historia |
| `POST /api/billing/checkout {amount_usd}` | adres checkoutu (10–1000 USD, tylko `prepaid`) |
| `POST /api/billing/sandbox/complete` | płatność testowa (tylko workspace, który ją rozpoczął) |
| `POST /api/billing/webhooks/{stripe,paddle}` | webhooki dostawców (podpis zamiast sesji) |
| `PUT /api/billing/admin/account` | właściciel platformy: tryb, limit kredytu, dane do faktury |
| `POST /api/billing/admin/credit` | właściciel platformy: kredyt, korekta, zwrot |
| `GET /api/billing/admin/statement?workspace=&month=` | właściciel platformy: zestawienie miesięczne |

## Synvio

- **Klienci Synvio** płacą w portfelu Synvio. Każda tura Kaelii to wpis `kind: ai`, `operation: kaelia` z kosztem Kaelii w szczegółach. Kwota to koszt Kaelii × `KAELIA_PRICE_MULTIPLIER` (domyślnie 2), z blokadą przed turą (`KAELIA_TURN_RESERVE_USD`) i rozliczeniem po niej.
- **Synvio płaci Kaelii.** Agent „Synvio Workspace” należy do workspace'u, w którym go utworzono. Dziś jest to workspace właściciela (`internal`, bez opłat). Po rozdzieleniu firm załóż Synvio osobne konto w Kaelii i ustaw je jako `postpaid`:
  `PUT /api/billing/admin/account {"workspace": "<id>", "mode": "postpaid", "credit_limit_usd": "500", "customer": {"name": "SYNVIO Core", "tax_id": "…"}}`.
  Fakturę wystawiasz z `GET /api/billing/admin/statement`.
- **Wpłaty do portfela Synvio:** dziś „funding is arranged with the team”. Podłączenie checkoutu w Synvio to osobny krok. Najprościej użyć tego samego wzorca dostawców (sandbox / Stripe / Paddle) zasilającego `organization_wallets`.

## Zakładanie agenta dla integracji

`POST /api/embed/v1/provision` z nagłówkiem `X-Kaelia-Provision` (działa tylko, gdy ustawiono `KAELIA_PROVISION_SECRET`) tworzy albo aktualizuje agenta po nazwie, zapisuje sekrety i zwraca nowe klucze. Służy do podłączenia Synvio bez ręcznego kopiowania kluczy. Po użyciu usuń zmienną.
