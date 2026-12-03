---
tags: [perx, piattaforma, web]
updated: 2026-12-03
---

# Altre web app satellite

App Next.js più piccole o meno "core" rispetto a [[Portal-Web-Assicurati]] e [[CatDispatcher]],
ma parte dello stesso monorepo/deploy Vercel (vedi [[04-Infrastruttura-e-Deploy]]).

## Bignami Online (`apps/bignami-online`)

Web app per consultare e gestire i "bignami" di polizza (riassunti/condizioni polizza).

- Usa lo **stesso progetto Supabase/Postgres** di PerX, ma le tabelle vivono nello schema
  dedicato **`bignami`** (non `public`), per non collidere con le tabelle applicative PerX.
- Variabili chiave: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`,
  `NEXT_PUBLIC_SUPABASE_DB_SCHEMA=bignami`, `NEXT_PUBLIC_SITE_URL` (produzione:
  `https://bignami.perx.it`; alias secondario: `https://bignamionline.pynkstudio.eu`).
- Lo schema `bignami` deve essere esposto nella Data API di Supabase e avere grant/RLS applicati
  dalle migrazioni PerX.
- Stack: Next.js App Router (migrato da Vite, `react-router-dom` ancora presente), React,
  TypeScript.
- Dal 2026-11-07 il client e i tipi generati puntano coerentemente allo schema `bignami` (incluse
  le mutation tipizzate); il typecheck globale è tornato verde.
- Dominio principale: `bignami.perx.it`; `bignamionline.pynkstudio.eu` resta alias secondario
  instradato dallo stesso gateway per condividere SSO/policy con gli altri portali (vedi
  [[05-Stato-Sviluppo-e-Roadmap]] e [[06-Decisioni-e-Intenzioni-Future]]).
- Dal 2026-11-25 l'origin Vercel `bignami-online.vercel.app` è in produzione e il gateway è
  configurato per inoltrarlo. Il canonical dell'app punta a `bignami.perx.it`.

## PerX Insight Studio (`apps/perx-insight-studio`)

Landing marketing di PerX (`perx.it` e alias collegati), con URL localizzati e rilevamento della
lingua del browser per gli accessi privi di prefisso.

- **Home:** `/it` e `/en`; introducono PerX attraverso una singola pratica demo, con CTA verso
  percorso e contatto. Il vecchio ingresso non prefissato viene rediretto dal `proxy.ts` verso la
  lingua preferita (`it` come fallback).
- Home rivista il 2026-12-03 per la presentazione Vercel X: anteprima della pratica cliccabile,
  contesto condiviso fra i soggetti, problema operativo, dossier/comunicazioni/territorio, ruolo
  di supporto dell'IA e supervisione del perito, invito alla simulazione e contatto. Testi IT/EN;
  l'anteprima non mostra una percentuale di avanzamento inventata. La home evita etichette ripetitive sui dati dimostrativi; la distinzione tra simulazione e flusso previsto resta nel percorso.
- **Percorso:** `/it/come-funziona` e `/en/how-it-works`; simulazione interattiva della pratica
  fittizia `26-123456`, fenomeno elettrico su pompa sommersa: analisi iniziale e invito al
  portale → scelta fascia → giornata CAT con data/fascia coerenti → perizia assistita e bignami
  apribile → invio atto → email dell'agenzia, task e suggerimento di chiamata → telefonata
  simulata → solleciti e verifica dell'atto firmato. Le schermate native sono reinterpretazioni web
  basate sulle viste SwiftUI; il selettore fasce è **lo stesso componente React** del portale
  (`apps/portal-web/components/inspection-availability-grid.tsx`). Dati e azioni sono simulati.
  La demo illustra la chiusura a sistema come scenario obiettivo; il flusso reale mantiene la
  conferma del perito prevista da [[Regia-Agenti-e-Tenant-Chiari]]. Non è un collegamento ai
  servizi reali.
- Dal 2026-12-03 la cornice distingue le **spiegazioni e i comandi della demo** dalle superfici
  prodotto. La ricostruzione delle viste native segue `CATNavigatorView`, `PeriziaView` (schede
  Perxia, Quadro Contrattuale, Elaborato Calcoli e popover Bignami), `EmailThreadView`,
  `TelefonoCommunicationView` e `AttoView`. Fonte dei dati IA, brief automatico, preferenza
  dell'agenzia e controlli futuri dell'atto sono presentati come scenario illustrativo, non come
  garanzia che siano già disponibili nelle viste native. Se vengono
  selezionate più fasce, la demo usa la prima per la route CAT.
- Revisione 2026-12-03 per la candidatura **Vercel X**: demo IT/EN con scelta appuntamento senza
  conteggio dei tecnici, proposta CAT anonima accettabile, aggiornamenti all'assicurato, perizia,
  scomposizione della stima e controlli dell'agente, invio atto prima della mail dell'agenzia,
  task con analisi, chiamata e ricezione dell'atto firmato. Le automazioni e i controlli in demo
  sono scenari illustrativi e non dimostrano l'effettiva disponibilità delle funzioni operative.
- Il comando per avanzare nella demo riporta alla testa del percorso con scorrimento a molla e durata adattata alla distanza, in parallelo al cambio schermata; il movimento è disattivato con la preferenza di movimento ridotto.
- Il diario demo mostra eventi, autori umani e assistenti (Elettra per comunicazioni e coordinamento, Sparky per la perizia); le date sono calcolate rispetto alla prima fascia scelta, inclusa la data del sopralluogo.
- Il prospetto di liquidazione nella scheda Elaborato Calcoli mostra barre proporzionali per richiesto, differenza esclusa, accertato, franchigia e liquidabile, in IT/EN.
- L'introduzione del percorso passa direttamente dal titolo e dalla premessa alla demo, senza un
  riepilogo separato di riferimento, assicurato, polizza e comune.
- Dal 2026-12-03 pagine legali `/{it,en}/privacy` e `/{it,en}/cookie-policy`, linkate da footer e
  form; testi in `src/content/legal.ts`, schermata `src/screens/Legal.tsx`. Titolare: PYNK STUDIO
  di Pernozzoli Massimo (dati dall’informativa di pynkstudio.eu). I tempi di conservazione
  dichiarati (24 mesi contatti, 12 mesi registri email) non hanno cancellazione automatica. Nessun
  cookie non tecnico, quindi nessun banner: aggiungendo tracker vanno aggiornati testi e consenso.
- Dal 2026-12-03 il form di contatto passa da `POST /api/contact` (`src/lib/contact.ts`): lead nel
  CRM PynkStudio di admin.pynkstudio.eu tramite l’endpoint contatti del repo BePork (origine
  `perx-site`, interesse `PerX`), avviso a `info@perx.it` e conferma al mittente via **Resend** da
  `info@perx.it`. Serve `RESEND_API_KEY` sul progetto Vercel `perx-insight-studio`. Il consenso
  agli aggiornamenti è registrato sul contatto CRM (interesse `Aggiornamenti PerX` e nota con data);
  non esiste ancora un invio newsletter, né double opt-in. Per `perx-site` l’endpoint BePork scrive solo CRM e push, senza
  email proprie: avviso e conferma (HTML con marchio PerX, `confirmationEmail`) li manda PerX. **Lovable non è più usato**: le funzioni
  email in `supabase/` (e la pagina `unsubscribe` che le chiama) sono residui, non usati dal form.
- SEO: `src/app/sitemap.ts` genera `https://perx.it/sitemap.xml` (home, percorso, privacy e cookie
  in IT/EN con alternate), segnalata in `public/robots.txt`. Canonical definito per pagina;
  `unsubscribe` e pagine inesistenti sono `noindex`. Una nuova pagina pubblica va aggiunta alla
  sitemap. `www.perx.it` è sul progetto Vercel `perx` con redirect 308 a `perx.it` (2026-12-03); su Register
  il record `www` deve essere `CNAME 844adfe4500825cf.vercel-dns-017.com.`, senza redirect di Register.
- Le pagine, form, validazioni, toast, stati di unsubscribe e email di contatto hanno copy IT/EN;
  il form invia `locale` per localizzare la conferma.
- Il Supabase dedicato (`apps/perx-insight-studio/supabase/`) non è più usato dal form di
  contatto; resta solo per la pagina di disiscrizione dei vecchi link.
- Struttura: route native in `src/app/[locale]/`, `src/proxy.ts`, copy in
  `src/i18n/marketing.ts`, superfici demo in `src/components/Caseboard.tsx` e
  `src/components/JourneyBoard.tsx`, `src/integrations`. Stack: Next.js 16 App Router, React 18,
  TypeScript; `react-router-dom` non è più usato da Insight Studio.
- Progetto Vercel separato rispetto al gateway portale (vedi [[04-Infrastruttura-e-Deploy]]).

## Randa / Studio Randa (`apps/randa`)

App Next.js 16 App Router minimale (`@supabase/supabase-js`, `@tanstack/react-query`,
`react-router-dom`, `zod`). Dominio previsto `randapro.it`. **Non ha un proprio `README.md`** nel
repo, ma il suo contesto è chiarito da un materiale di riferimento presente nel vault:
`Documentation/Studio_Randa_Process_Deck.pptx` (pitch deck datato 2026-06).

**Studio Randa** è uno **studio peritale specializzato in sinistri property**, con focus specifico
sulla garanzia da **fenomeno elettrico**, che opera con una rete di periti e tecnici (CAT)
coordinata sul territorio nazionale ed è interlocutore diretto delle compagnie mandanti. La sua
intera operatività gira su PerX ("PerX è la piattaforma operativa dello studio"). `apps/randa` è
quindi presumibilmente il **sito vetrina/commerciale di Studio Randa** (per presentarsi alle
compagnie mandanti), non un prodotto assicurativo separato — da confermare leggendo il codice di
`apps/randa/src` se questa nota va approfondita ulteriormente.

Il deck descrive anche, a livello di prodotto/marketing, l'intera value proposition di PerX
lato Studio Randa: piattaforma unica (app perito, hub comunicazioni, portale assicurati, AI
"Elettra & Sparky" — vedi [[AI-Locale-e-Cloud]]), ciclo di vita del sinistro tracciato (vedi
[[Gestione-Sinistri]]), vantaggi dichiarati verso la compagnia mandante: tempi certi, qualità
costante, scalabilità e trasparenza.

---
Ultimo aggiornamento: 2026-12-03
