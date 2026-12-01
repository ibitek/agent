# Research: Copilot wykonujący polecenia pracownika (Synvio Workspace)

Stan na 2026-12-01. Źródła na końcu; większość cen pochodzi z serwisów porównawczych (często konkurentów opisywanych firm), więc przed użyciem w materiałach sprzedażowych trzeba je potwierdzić na stronach producentów.

## Pomysł w jednym zdaniu
Pracownik obsługi klienta w Workspace pisze polecenie w języku naturalnym („anuluj to zamówienie, zwróć pieniądze i przeproś klienta”), a Kaelia układa plan akcji w Shopify i Workspace, pokazuje go do zatwierdzenia i wykonuje. Zamiast makr, które ktoś musi wcześniej zbudować i utrzymywać.

## Co robi konkurencja

Rynek dzieli się na dwie kategorie i żadna nie robi dokładnie tego:

1. **Autonomiczny agent AI dla klienta końcowego** (odpowiada klientowi sam). Akcje są **wcześniej skonfigurowane** (procedury, „actions”), rozliczenie **za rozwiązaną sprawę**.
2. **Copilot dla pracownika** (szkice, streszczenia, podpowiedzi). Akcje to **przyciski „jednym kliknięciem” dla zdefiniowanych operacji**, rozliczenie **za stanowisko miesięcznie**, jako dodatek do abonamentu helpdesku.

| Firma | Co robi dla pracownika | Akcje w sklepie | Cena (orientacyjnie) |
|---|---|---|---|
| **Gorgias** (lider Shopify) | Copilot: szkice, tłumaczenie, ton, streszczenie, predefiniowane akcje na zamówieniu. Gaia przyjmuje polecenia w języku naturalnym, ale **do konfiguracji** (kanały, workflow), nie do pracy na zgłoszeniach | AI Agent: anulowanie, zmiana adresu, reship, zwroty jako część tych akcji; skonfigurowane z góry, opt-in | ~$0.90–1.00 za automatyczną interakcję, nadwyżki do $1.50; Starter od ~$40/mies.; krytycy wskazują podwójne liczenie (zgłoszenie + interakcja AI) |
| **Intercom Fin** | Copilot jako płatny dodatek | Procedures: wieloetapowe zadania (zwroty, sprawdzenie uprawnień), ale **zdefiniowane wcześniej** | Fin $0.99 za „outcome”; Copilot ~$29–35/os./mies.; stanowiska od $29 |
| **Zendesk** | Copilot z Auto Assist: proponuje odpowiedzi **i akcje**, pracownik zatwierdza; akcje oparte na procedurach | Odczyt statusu może iść automatycznie; zwroty zalecane z zatwierdzeniem | Copilot $50/os./mies. + Suite Professional $115/os./mies.; pełny Copilot w Enterprise |
| **Decagon** (enterprise) | Decagon Assist (od 19.08.2026): streszczenia, szkice, **akcje jednym kliknięciem**; działa w Zendesk, Salesforce, Front | Przez integracje | Brak cennika, za rozwiązanie; szacunki od $1000+/mies. |
| **Kustomer** | Envoy (copilot) | Przez integracje | Stanowiska ~$89–139/os. (min. 8), copilot $40–50/os., AI $0.60–0.75 za rozmowę |
| **Richpanel** | Copilot: szkic + **sugerowane akcje**; zwrot/anulowanie/edycja zamówienia z ekranu zgłoszenia z uprawnieniami | Shopify | od $89/mies.; nowy model $500/mies. + $0.25/rozmowa + $100/stanowisko |
| **eDesk** (marketplace’y) | Copilot jako dodatek | Dane zamówień z Amazon, eBay, Walmart, Shopify; od 11.2026 synchronizacja wiadomości Allegro | $45–129 + $0.99 za rozwiązanie AI |
| **Tidio** (polska firma) | Inbox | Lyro: szczegóły zamówienia, zmiana adresu; anulowanie i zwrot robi pracownik ręcznie | Lyro od ~$32.50–39/mies. za 50 rozmów (płatne nawet bez rozwiązania) |
| **Zowie** (polskie korzenie, enterprise) | — | Zwroty, reship, reset hasła (deklaracje producenta) | Brak cennika; AWS Marketplace ≈ $1.38 za rozmowę; blog: $0.50–0.70 |

### Polski rynek
- **Responso (Base.com/BaseLinker):** obsługa wiadomości Allegro, autoresponder AI z bazą wiedzy i danymi zamówień. Odpowiada, nie wykonuje poleceń pracownika.
- **Asystent AI w Allegro Sales Center:** tylko odpowiada ze źródłami, **nie może nic zmienić na koncie**.
- **InPost:** własny agent AI dla klientów wykonujący operacje w systemach InPost; to rozwiązanie wewnętrzne, nie produkt dla sklepów.
- Nie znalazłem polskiego narzędzia, w którym pracownik sklepu wydaje polecenia AI, a ta wykonuje akcje w sklepie, przewoźniku i marketplace.

## Wnioski

### Czy to jest unikalne?
**Pozycja jest w dużej mierze wolna, ale okno jest krótkie.**
- Nikt z przejrzanych nie oferuje copilota, któremu pracownik **wydaje dowolne polecenie**, a ten **sam składa wieloetapowy plan z dostępnych narzędzi bez wcześniej skonfigurowanych procedur czy makr**.
- Najbliżej są: Zendesk Auto Assist (proponuje akcje z procedur), Decagon Assist i Richpanel Copilot (akcje jednym kliknięciem), Gorgias Gaia (polecenia w języku naturalnym, ale do konfiguracji).
- Wszyscy idą w tę stronę. Gorgias ma już rozumienie poleceń (Gaia) i akcje w Shopify, więc połączenie tego jest dla nich naturalnym krokiem. Przewaga czasowa to raczej miesiące niż lata.
- Brak istnienia trudno udowodnić. Przed hasłem „jedyni na rynku” warto zrobić triale Gorgias, Richpanel i Zendesk.

### Gdzie Synvio wygrywa
1. **Model pracy:** polecenie zamiast procedury. Pracownik nie czeka, aż admin zbuduje makro albo procedurę.
2. **Cena:** szczegóły poniżej.
3. **Wszystkie kanały w jednym miejscu**, z AI i handoffem: e-mail, czat, Instagram, Messenger, WhatsApp, docelowo głos.
4. **Polska i CEE:** Allegro, InPost, polski język. Globalni dopiero dodają Allegro (eDesk 11.2026), a polscy (Responso, Tidio) nie wykonują poleceń.
5. **Zaufanie:** plan przed wykonaniem, limity kwot, dziennik akcji. To odpowiedź na główną obawę („AI zrobi zwrot, którego nie powinno”) i zgodne z obecną filozofią Workspace („nic nie wysyła się automatycznie”).

### Cena: przykład dla małego sklepu
Założenia: 3 osoby w obsłudze, 1000 rozmów/mies., 500 poleceń dla copilota. Orientacyjnie, bez rabatów:

| | Miesięcznie |
|---|---|
| Zendesk Suite Professional + Copilot | 3 × ($115 + $50) ≈ **$495** + opłaty za AI agenta |
| Kustomer | min. 8 stanowisk × ~$89 ≈ **$712+**, plus copilot |
| Intercom (stanowiska + Copilot) | 3 × (~$29 + ~$35) ≈ **$190** + $0.99 za każde rozwiązanie Fin |
| Richpanel | **$89+** albo $500 w modelu AI |
| Gorgias | plan helpdesku + ~$1 za każdą interakcję AI |
| **Synvio dziś** | wiadomości ~$5 (1000 przych. + 1000 wych. e-maili) + AI. Polecenie Kaelii ≈ $0.001–0.01 (w testach: zadanie agenta ~$0.01 na Kimi K2.7 Code, rozmowa $0.0002 na Haiku 5.5), czyli 500 poleceń ≈ $1–5. **Razem ~$10–15** |

**Uwaga biznesowa: nie zaniżaj ceny.** Rynek płaci ~$1 za sprawę rozwiązaną przez AI i $30–50 za copilota na osobę. Synvio może liczyć np. **$0.03–0.10 za wykonane polecenie**: dalej 10× taniej niż konkurencja, a z realną marżą (koszt modeli to ułamek centa). Przy zbyt niskiej cenie trudno będzie sfinansować rozwój i wsparcie, a klienci mogą uznać produkt za „zabawkę”.

## Połączenia głosowe

| Składnik | Opcje | Koszt orientacyjny |
|---|---|---|
| Numer i telefonia (PL) | Twilio: numer komórkowy PL ~$4/mies., połączenia przychodzące ~$0.011/min; Telnyx: numery PL od ~$1/mies. | ~1–2 c/min |
| Gotowa platforma głosowa | Vapi: $0.05/min + koszty modeli i telefonii; Retell: od ~$0.07/min (zależnie od modelu do ~$0.31); ElevenLabs Agents: ~$0.08/min ponad plan + model językowy | — |
| Własny pipeline | OpenAI Realtime (rozliczenie za tokeny audio, ok. $0.06–0.24/min) albo STT + tani LLM + TTS | — |
| Łącznie | rynkowo ~$0.08–0.16/min | — |

**Rekomendacja:** zacząć od gotowej warstwy (ElevenLabs Agents albo Retell; sprawdzić jakość polskiego głosu i obsługę numerów +48). Handoff to przełączenie rozmowy na pracownika Workspace z transkrypcją i streszczeniem w zgłoszeniu. Po rozmowie ten sam copilot: „zrób to, o co prosił klient”. Własny pipeline dopiero przy dużym wolumenie, dla marży.

## Proponowany pierwszy etap (na jutro)
1. **Commerce Gateway:** akcje zmieniające dane, każda z podglądem przed wykonaniem, idempotencją i dziennikiem: anulowanie zamówienia, zwrot (pełny/częściowy), zmiana adresu, notatka/tag.
2. **Copilot w Workspace:** pole polecenia; Kaelia (pętla agenta z narzędziami, `LoopGuard`, budżet na polecenie) buduje plan z kontekstem zgłoszenia, pracownik zatwierdza, akcje się wykonują, szkic odpowiedzi trafia do edytora.
3. **Zasady per organizacja:** co może pracownik, a co admin, limity kwot, akcje wymagające drugiej osoby.
4. **Zestaw ocen:** ~30 typowych poleceń z oczekiwanymi akcjami (właściwe zamówienie, nic ponad polecenie, odmowa przy braku uprawnień).
5. **Strona synviocore.xyz:** dodać WhatsApp, Messenger i handoff (obecnie wymienione są tylko e-mail, czat i Instagram).

## Źródła
- Gorgias: [getmacha – Gorgias for Shopify](https://www.getmacha.com/blog/gorgias-for-shopify), [usecarly – Gorgias AI](https://www.usecarly.com/blog/gorgias-ai/), [saaszap – Gorgias review](https://saaszap.com/gorgias-review/), [Gorgias AI](https://www.gorgias.com/ai), [Gorgias docs – AI Agent explained](https://docs.gorgias.com/en-US/ai-agent-explained-497772), [eesel – Gorgias AI copilot](https://www.eesel.ai/blog/gorgias-ai-copilot)
- Intercom: [Intercom pricing](https://www.intercom.com/pricing), [getmacha – Fin guide](https://www.getmacha.com/blog/intercom-fin-ai-agent-complete-guide), [socialintents – Intercom pricing](https://www.socialintents.com/intercom-pricing.html)
- Zendesk: [getmacha – Zendesk Copilot](https://www.getmacha.com/blog/zendesk-copilot-explained), [eesel – Zendesk Copilot](https://www.eesel.ai/blog/zendesk-copilot), [getmacha – AI drafts for approval](https://www.getmacha.com/blog/ai-draft-replies-zendesk-agent-approval)
- Decagon: [eesel – Decagon](https://eesel.ai/blog/decagon), [fin.ai – Decagon pricing](https://fin.ai/learn/decagon-ai-pricing)
- Kustomer: [aide.app – Kustomer pricing](https://aide.app/compare/kustomer-pricing), [myaskai – Kustomer pricing](https://myaskai.com/blog/kustomer-pricing-explained)
- Richpanel: [Shopify App Store](https://apps.shopify.com/customer-support), [chatarmin – Richpanel pricing](https://chatarmin.com/en/blog/richpanel-pricing), [eesel – Richpanel pricing](https://www.eesel.ai/blog/richpanel-pricing)
- eDesk: [eesel – eDesk pricing](https://www.eesel.ai/blog/edesk-pricing), [eDesk – marketplaces](https://www.edesk.com/marketplaces/)
- Tidio: [aide.app – Tidio](https://aide.app/compare/tidio), [aivastark – Gorgias vs Tidio](https://www.aivastark.com/blog/gorgias-vs-tidio)
- Zowie: [eesel – Zowie pricing](https://www.eesel.ai/blog/zowie-pricing), [getmacha – Zowie](https://www.getmacha.com/blog/zowie-complete-guide)
- Przegląd copilotów: [Assembled – AI copilots](https://www.assembled.com/blog/ai-copilots-customer-support), [Kustomer – AI copilots](https://www.kustomer.com/resources/blog/ai-copilots-for-support-teams/)
- Polska: [Base.com – Responso](https://base.com/pl-PL/pomoc/wiedza/responso/), [Base.com – AI w BaseLinkerze](https://base.com/pl-PL/blog/funkcje-ai-w-baselinkerze/), [Allegro – asystent AI w Sales Center](https://spolecznosc.allegro.pl/t5/zaawansowani-sprzedawcy/w-sales-center-czeka-asystent-ai-sprawd%C5%BA-jego-mo%C5%BCliwo%C5%9Bci/m-p/1183340), [Super Biznes – InPost AI w obsłudze](https://superbiz.se.pl/wiadomosci/inpost-stawia-na-sztuczna-inteligencje-firma-robi-rewolucje-w-obsludze-klientow-aa-Qsm1-gvYo-hDus.html)
- Głos: [morphllm – voice platforms](https://www.morphllm.com/best-ai-voice-agent-platforms), [aliteq – cost per minute](https://aliteq.com/ai-voice-agent-cost-per-minute-2026), [Retell – spend](https://www.retellai.com/blog/how-much-should-you-spend-on-an-ai-voice-agent), [Twilio Voice – Polska](https://www.twilio.com/en-us/voice/pricing/pl), [Telnyx – numery PL](https://telnyx.com/phone-numbers/poland.md)
