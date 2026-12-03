---
tags: [perx, funzionalita, ai, ollama]
updated: 2026-12-03
---

# AI locale e cloud

PerX combina AI locale (privacy, nessuna dipendenza da rete/costi cloud per certi task) e AI
cloud (modelli più capaci per compiti che lo richiedono).

## Agenti AI applicativi: Elettra e Sparky

Sul piano di prodotto (fonte: `Documentation/Studio_Randa_Process_Deck.pptx`, 2026-06) l'AI di
PerX è presentata all'utente come due agenti dedicati:

- **⚡ Elettra — la segretaria virtuale dello studio**: triage automatico di mail, WhatsApp e
  Telegram con generazione dei task corretti (vedi [[Comunicazioni]], [[Gestione-Sinistri]]);
  bozze di risposta pronte per approvazione del perito; verifica di conformità della perizia ai
  protocolli di compagnia; coordinamento di assegnazioni e calendario di lavoro; può operare sui
  portali delle compagnie per integrarli in PerX.
- **✦ Sparky — il perito esperto dello studio**: assiste nella compilazione guidata della perizia
  tecnica; accede al database normativo, tabelle e precedenti per le stime di danno; suggerisce
  completamenti automatici basati su sinistri analoghi; effettua il controllo "authority" (segnala
  se l'importo richiede passaggio al controllore — vedi [[Gestione-Sinistri]]); supporta i CAT
  nelle verifiche e nei sopralluoghi su iPad.

Questi nomi sono il framing di prodotto rivolto a periti/compagnie; a livello tecnico si
appoggiano ai componenti descritti sotto (`AIManager`, `CloudAIService`/`ClaudeAIService`,
`LocalModelService`, servizi backend `ai_*`). Se nel codice emerge una mappatura esplicita
nome-agente ↔ servizio, aggiornare questa nota con il collegamento preciso.

> [!note] Direzione pianificata (2026-11-26)
> L'IA di PerX dovrebbe organizzarsi attorno a una **Regia** di agenti che gestisce i sinistri
> con una scala di livelli (regole → Apple Intelligence on-device → Private Cloud Compute/Ollama
> → cloud → perito supervisore). Piano → [[Regia-Agenti-e-Tenant-Chiari]].

Dal 2026-12-02 il worker Regia sul Mac può classificare con Foundation Models un lavoro
`classifica_mail` già accodato: accetta solo una delle cinque categorie previste (atto firmato, sollecito, contestazione, IBAN, altro:
Chiari non ha una mail di assegnazione), registra il risultato come proposta e rinvia se il modello non è
disponibile; una risposta non valida è invece un errore, che consuma un tentativo e fa salire di livello.
Dal 2026-12-03 il worker non usa la sessione del perito ma un token agente di un'ora
(`POST /auth/agent-token`), che non può approvare, rispondere alle Questioni né scegliere lo stato come
perito.
Il worker dichiara tipi, livelli e risorse supportati e rinnova il lease durante l'elaborazione.
Non esiste ancora un produttore automatico Gmail → Regia né una verifica di qualità sul corpus;
il comportamento `mac_idle` attuale indica solo se PerX è inattiva, non l'inattività reale del Mac.
La collaborazione esterna iniziale usa un'API HTTP con delega temporanea a una pratica e un
adattatore MCP locale stdio per leggere la pratica e aprire questioni: vedi
[[Regia-Agenti-e-Tenant-Chiari]]. Non è ancora disponibile un server MCP remoto con OAuth.

## Local Agent (AI locale su macOS)

`PerXLocalAgentClient` è **l'unico confine** tra l'app e le dipendenze locali esterne: i servizi
applicativi non lanciano comandi, non ispezionano path di installazione tool, non chiamano
direttamente gli endpoint HTTP di Ollama.

Responsabilità del Local Agent:
- discovery e stato strutturato delle dipendenze: Homebrew, Python, Node.js, Ollama, ZIP/Unzip;
- monitoraggio periodico delle dipendenze;
- installazione/aggiornamento via Homebrew dove supportato;
- esecuzione script Python per compatibilità Excel, bridging MLX legacy, build RAG;
- creazione archivi ZIP;
- lifecycle di Ollama (avvio/health check/lista modelli/import GGUF/generazione testo, streaming
  e richieste vision).

Funzionalità Swift-native e chiamate a API remote (Cloud, Hub, OAuth) **restano nell'app** e non
sono proxate dal Local Agent.

### Route Ollama

Solo il Local Agent parla con Ollama:
- `GET http://localhost:11434/api/tags` — health check + lista modelli.
- `POST http://localhost:11434/api/generate` — generazione testo locale (lo stesso endpoint
  riceve un array `images` per l'analisi vision locale).

`LocalAIService` è la facciata app-facing: valida la configurazione del modello e delega ogni
operazione Ollama a `PerXLocalAgentClient`.

### Architettura XPC

`PerX Local Agent` è un servizio XPC embedded, bundle id `it.pernozzoli.PerX.LocalAgent`. Xcode lo
impacchetta sotto `PerX.app/Contents/XPCServices` e lo firma insieme all'app.

- L'app compila solo `XPCPerXLocalAgentClient`: serializza richieste via `NSXPCConnection`, riceve
  errori strutturati e usa un endpoint XPC di callback per i token Ollama in streaming.
- Il target helper (`PerXLocalAgentService/`) compila `InProcessPerXLocalAgent`: è l'unico
  componente che lancia processi, ispetta path eseguibili locali o contatta endpoint Ollama su
  localhost.
- `PerXLocalAgentShared/` contiene i contratti condivisi tra client e servizio.
- Il servizio XPC avvia il monitoraggio delle dipendenze quando viene attivato: refresh delle
  versioni installate a ogni heartbeat, controllo aggiornamenti Homebrew a cadenza più lenta. Un
  futuro LaunchAgent potrebbe adottare lo stesso contratto `PerXLocalAgentClient` per continuare
  il monitoraggio anche a PerX chiuso (non ancora implementato).

### Distribuzione
Target principale per Developer ID diretto, hardened runtime, no assunzioni sandbox App Store.
Per il rilascio: archiviare e notarizzare l'intero bundle (app + XPC service annidato), mantenendo
hardened runtime attivo sull'XPC service, con lo stesso workflow Developer ID.

## AI lato app (`PerX/Services/AI/`)

- `AIManager` — orchestratore. Dal 2026-11-27 la coda e il campionamento di
  `ResourceMonitor` partono solo mentre c’è un task in corso o in attesa. La schermata
  impostazioni AI tiene il monitor acceso finché è visibile, poi lo rilascia.
- `AppleAIService` — unico provider generativo on-device per Apple Intelligence. Dal 2026-12-02
  usa esclusivamente `FoundationModels` / `SystemLanguageModel` su macOS e iOS 26+: verifica
  `availability` con il motivo preciso (modello in download, Apple Intelligence disattivata,
  hardware non idoneo), crea una `LanguageModelSession` indipendente per ogni richiesta e non
  spaccia più un'euristica `NaturalLanguage` per una risposta IA. Per riassunti e riscritture
  usa le guardrail `permissiveContentTransformations`, pensate da Apple per trasformazioni
  text-to-text; il contenuto di email/documenti resta delimitato come dato, non come istruzione.
- `AppleIntelligenceService` conserva estrazioni deterministiche (date, importi, riferimenti),
  ma delega a `AppleAIService` tutti i riassunti e le riscritture usati da mail, diario,
  WhatsApp, descrizione rischio e composizione email. Il pulsante «Riassumi» nel dettaglio
  WhatsApp usa ora lo stesso percorso e mostra avanzamento/esito invece di restare un TODO.
  L'analisi semantica delle comunicazioni dichiara esplicitamente il formato JSON richiesto;
  prima riceveva invece un dizionario Swift incompatibile con il suo parser.
- Il riepilogo IA della Dashboard richiede Apple Intelligence reale, senza fallback a un altro
  provider sotto la stessa etichetta. Se il modello non risponde, la UI mostra un riepilogo
  locale deterministico con una nota esplicita; le Impostazioni espongono lo stato runtime reale.
- **Proattività della Regia (2026-12-03).** `RegiaWorker` e `Regia/Proattivita/` usano `AppleAIService` (livello L1,
  nessun dato esce dal Mac) per classificare i file di una pratica, verificare un atto firmato e preparare la bozza
  di perizia; i dati dichiarati dal modello (IBAN, importi, nomi, frasi di polizza) valgono solo se sono scritti
  nel testo letto, e il backend riapplica le sue regole. Fatti verificati su Apple Intelligence reale: contesto di
  8192 token (si passano estratti ≤ ~5500 caratteri), nessun allegato immagine/PDF (si passa il testo letto da
  PDFKit/OCR più le etichette Vision), risposte talvolta racchiuse in recinti ```. Dettagli e limiti →
  [[Regia-Agenti-e-Tenant-Chiari]] §3.11.
- **Regia → `AIManager` (2026-12-03).** Il worker della Regia non chiama più `AppleAIService` direttamente: usa
  `AIManager.esegui(_:timeout:)` (nuovo, async), con task `.textAnalysis`, priorità `.primary`, provider
  `appleIntelligence` e `allowFallback: false`. Il task è marcato «riservato»: non entra nello storico (che finisce in
  `UserDefaults` per tre giorni con prompt e risultati interi) e il risultato non resta in `taskResults`. Ha un limite
  di tempo di 180 s.
- **Valutazione di `AIManager` (2026-12-03).** Funziona come coda centrale, ma ha difetti: (1) lo storico persiste
  `AITask.parameters` e risultati in chiaro in `UserDefaults` — per dati riservati va evitato (risolto solo per i task
  riservati); (2) `taskResults` non viene mai svuotato; (3) nessun timeout per task: un modello bloccato occupa uno slot
  per sempre (aggiunto in `esegui`); (4) `suspendSecondaryTasks` annulla il `Task` ma `resumeSecondaryTasks` rilancia
  `processTask`: rischio di doppia esecuzione, per questo la Regia usa `.primary`; (5) catene di fallback silenziose
  (es. `chat` → Phi-3 → Apple) che cambiano il modello sotto la stessa etichetta; (6) i provider cloud sono stub
  (`modelUnavailable`) e il provider finale predefinito è `cloudOpenAI`; (7) `maxRetries` non è usato; (8) 926 righe,
  tutto su `@MainActor`, API a callback. Da ripulire: vedi [[06-Decisioni-e-Intenzioni-Future]] (2026-12-03).
- **OCR documenti (2026-12-03).** `Services/Files/DocumentOCRService.swift`, usato dal lettore della Regia (`RegiaLettore`)
  per scansioni e immagini: `VNRecognizeTextRequest` in `it-IT`/`en-US` più `RecognizeDocumentsRequest` (macOS 26) per le
  tabelle, rese come righe `a | b | c` al loro posto nel testo. Le celle vuote si riempiono con il testo letto sulla pagina
  o rileggendo la cella ingrandita (cifre isolate, max 40 celle); ciò che la tabella non riporta non si scarta. Se la
  lettura documenti fallisce resta il testo semplice. Il PDF nato digitale usa sempre il testo nativo. `MediaEditorService`
  (OCR manuale del visualizzatore) ora imposta le lingue ma non ricostruisce tabelle. Provato su un preventivo sintetico
  (tabella completa; circa 0,8 s a caldo, circa 48 s al primo uso di un eseguibile nuovo su M2 Max), non su documenti reali.
- `CloudAIService` / `ClaudeAIService` — AI cloud.
- `LocalModelService` — AI locale (si appoggia al Local Agent per Ollama).

## AI lato backend

- `routes_ai_chat.py`, `routes_ai_prompts.py`, `routes_ai_routing.py`.
- Modelli: `ai_chat.py`, `ai_prompt_template.py`, `ai_prompt_template_version.py` (versioning dei
  prompt), `ai_routing_policy.py`, `ai_analysis_run.py`.
- `communication_ai_triage.py` — triage assistito da AI sulle comunicazioni in ingresso.
- Sviluppo recente (da migrazioni Alembic): **AI prompt versioning & routing runs**, seed di
  default prompt AI per sinistri.

## Process jobs verso il Mac mini

Per lavoro pesante o legato a risorse locali (es. analisi con modello MLX), il backend non esegue
il lavoro nel processo API: accoda un record in `process_jobs`. Un worker sul Mac mini fa polling
(`GET /api/v1/process-jobs/jobs/claim?worker_id=<id>&limit=3` con header
`X-PerX-Worker-Secret`), invia heartbeat se il lavoro dura a lungo, poi chiude con `complete` o
`fail`. Automazione già accodata: `local_ai.diary_entry_analysis` (comunicazioni/allegati legati a
un sinistro). Feature flag: `FF_LOCAL_AI_PROCESS_JOBS_ENABLED`. Vedi anche
[[04-Infrastruttura-e-Deploy]].

---
Ultimo aggiornamento: 2026-12-02
