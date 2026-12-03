---
tags: [perx, piattaforma, backend, api]
updated: 2026-12-02
---

# Backend Cloud API

Backend **FastAPI** (Python), cuore dati/API della piattaforma. Struttura in `backend/app/`:

```
app/
├── main.py              # entry point FastAPI
├── core/                # config, database (SQLAlchemy async), security (JWT), logging
├── models/              # modelli SQLAlchemy (~45 file)
├── schemas/              # schemi Pydantic
├── services/             # business logic (~38 servizi)
└── api/v1/               # route HTTP (~32 file)
migrations/                # migrazioni Alembic (41+ revisioni)
```

Stack e deploy → [[03-Stack-Tecnologico]], [[04-Infrastruttura-e-Deploy]]. Setup locale
dettagliato → `backend/README.md`.

## Pool di connessioni isolati e sync Gmail (2026-12-03)

Indagine su `QueryCanceledError` (statement timeout su `mailboxes ... FOR UPDATE`) e
`QueuePool limit of size 5 overflow 10` che facevano fallire le chiamate PSTN inbound. Causa
radice e correzioni (dettaglio e criticità residue → [[06-Decisioni-e-Intenzioni-Future]]):

- **Tre engine separati** in `app/core/database.py`: `api` (richieste normali), `realtime`
  (webhook LiveKit, azioni chiamata, token, resolve → dependency `get_realtime_db`) e `background`
  (sync Gmail, mail programmate, automazioni, workflow ispezioni/videoperizie). Dimensioni e
  timeout in `config.py` (`DB_*_POOL_*`, `DB_*_STATEMENT_TIMEOUT_MS`). Ogni connessione ha
  `application_name` (`perx-api|realtime|background`), `statement_timeout`, `lock_timeout` e
  `idle_in_transaction_session_timeout` (saltati dietro PgBouncer/Supavisor). `GET /health/db-pools`
  espone le metriche dei pool; `scripts/db_diagnostics.sql` raccoglie le query su
  `pg_stat_activity`, `pg_locks`, `pg_blocking_pids()`.
- **Gmail push senza lock**: `accept_push` non fa più `SELECT … FOR UPDATE` sulla mailbox né I/O
  Gmail: salva l'evento in una transazione breve, risponde subito e schedula la sync sul pool
  background. La serializzazione per mailbox è in `services/mailbox_sync_coordinator.py`
  (single-flight + coalescing delle notifiche duplicate, semaforo globale
  `GMAIL_SYNC_MAX_CONCURRENT`) più, tra istanze, una lease advisory Postgres per mailbox
  (`mailbox_lease`, su connessione dedicata del pool background, non attiva dietro PgBouncer). Ogni chiamata HTTP (Gmail, token OAuth, Storage, retry allegati)
  restituisce prima la connessione al pool (`_release_connection`), niente più "idle in transaction".
- **Webhook LiveKit**: l'identificazione del chiamante (claim/rubrica) è best-effort in un
  SAVEPOINT con `statement_timeout` di `VOICE_CALLER_LOOKUP_TIMEOUT_MS` (800 ms): se fallisce lo
  squillo parte col solo numero. Il push VoIP APNs gira in un task a parte con sessione propria.
  Latenza loggata (`webhook_handled`, `elapsed_ms`).
- Corretti due bug in `livekit_webhook_service.py`: `normalize_sip_caller` restituiva sempre `None`
  (corpo finito dopo il `return` di `inbound_did_candidates`) e un DID `39…` generava anche il
  candidato errato `+3939…`.
- Test: `tests/test_db_isolation_concurrency.py` (pool reali, sync Gmail simultanee + chiamate
  inbound/outbound/interne, con controllo negativo sul pool condiviso).

## Call log sincronizzato e suggerimenti contatti (2026-12-03)

Il server è la fonte di verità dello storico chiamate: ogni client dell'utente (Mac, Lite, iPad) legge lo stesso log, quindi una chiamata ricevuta/effettuata/gestita da un altro dispositivo (anche mentre il client era offline) compare dopo il prossimo delta sync.

- `GET /api/v1/communications/call-log?limit&updated_since&before` → `{items, server_time, has_more}`. Delta: il client ripassa `server_time` come `updated_since` (con 5 s di sovrapposizione). Una riga per chiamata (`CommunicationSession`), scoping tenant + utente (servizio `call_log_service.py`). `outcome`: `ringing|active|answered|missed|handled_elsewhere|rejected|failed|ended`; `answered_by_me`, `answered_by_user_id/device_id`, dati pratica collegata.
- `GET /api/v1/communications/contacts?q&limit` → suggerimenti per sezione `recent|team|rubrica|claim`, filtrati per tenant e utente.
- SSE: nuovo evento `call_log_changed` (emesso a ogni cambio di stato di una sessione, via `CallLogService.notify_changed`) oltre a `incoming_call` e `call_ended`; i client rispondono con un delta sync.
- Client: `SharedPush/CallLogSync.swift` (`CallLogStore`, `ContactSuggestionsClient`, protocollo `CallLogHTTP`), cache su disco per tenant+utente, polling di sicurezza 60 s, trigger su avvio/foreground/riconnessione/SSE. Test: `backend/tests/test_call_log_sync.py`.

## Test e CI

`backend/requirements-dev.txt` estende le dipendenze runtime con pytest, pytest-asyncio,
pytest-cov e Ruff; `pyproject.toml` contiene configurazione, marker e coverage. La baseline del
2026-11-07 è di 28 test verdi, principalmente helper puri più i contratti health/root. Il workflow
`backend-ci.yml` usa Python 3.11 e Postgres 16, applica tutte le migrazioni su database vuoto e
pubblica `coverage.xml`. La coverage globale osservata (38%) deriva anche dall'import di tutte le
route e non va interpretata come copertura funzionale: test API/DB/auth restano il prossimo passo.

## Aree funzionali principali (da `api/v1/`)

| Area | File route | Note |
| --- | --- | --- |
| Autenticazione & utenti | `routes_auth.py`, `routes_profiles.py`, `routes_invitations.py`, `routes_user_settings.py`, `routes_user_directory.py`, `routes_devices.py` | Base per il login unificato — vedi [[Login-Unificato-SSO]] |
| Tenant & admin | `routes_tenants.py`, `routes_admin.py`, `routes_admin_errors.py` | Multi-tenant nel codice, `SINGLE_TENANT_MODE=False` in produzione (vedi [[05-Stato-Sviluppo-e-Roadmap]]). `routes_admin*` accetta anche un bridge API key per PynkStudio, vedi sotto |
| Sinistri | `routes_claims.py`, `routes_actors.py`, `routes_documents.py`, `routes_folder_packages.py`, `routes_attachments.py`, `routes_diary.py`, `routes_inspections.py` | Vedi [[Gestione-Sinistri]] |
| Comunicazioni | `routes_communications.py`, `routes_emails.py`, `routes_email_processing.py`, `routes_processed_emails_sync.py`, `routes_whatsapp.py`, `routes_internal_chat.py`, `routes_realtime.py` | Vedi [[Comunicazioni]] |
| Task | `routes_tasks.py` | Vedi [[Sistema-Task]] |
| AI | `routes_ai_chat.py`, `routes_ai_prompts.py`, `routes_ai_routing.py` | Vedi [[AI-Locale-e-Cloud]] |
| Portale assicurati | `routes_portal.py`, `routes_portal_me.py` | Vedi [[Portal-Web-Assicurati]] |
| CAT Dispatcher | `routes_cat_dispatcher.py` | Vedi [[CatDispatcher]] |
| Videoperizia | `routes_videoperizia.py` | Vedi [[Videoperizia]]. Chiusa se il tenant non ha la capacità |
| Regia | `routes_regia.py`, `core/agent_access.py` | Profilo, stati, revisioni, questioni, regole, lavori con lease e scala L0–L4. Il worker usa un token agente (`POST /auth/agent-token`, 1 ora); approvare, rispondere alle Questioni, confermare regole e registrare l'IBAN firmato richiedono la sessione del perito. Il lease è serializzato per studio (`pg_advisory_xact_lock`). Il codice di stato del tenant sta in `claim_workflows.tenant_state_code` (migrazione `047`). Proattività locale (§3.11): `POST /regia/pianifica`, `GET /regia/lavori/{id}/materiali` e `…/materiali/{kind}/{item}` (solo il lavoro del worker), `POST /regia/esclusioni`, `GET /regia/pratiche/{id}/revisioni`, `GET /regia/pratiche/{id}/chiusura` e `POST …/chiusura/conferma` (solo perito). Passaggi e avvio (§3.12): `GET /regia/pratiche/{id}/passaggi` (stato, `da_fare`, avanzamento, blocchi), `POST /regia/pratiche/{id}/passaggi/{passaggio}`, `POST /regia/pratiche/{id}/scarico`; `POST /claims` avvia lo scarico per gli studi Chiari; l'invio dell'atto richiede una stima salvata. Portali e coda (§3.13): `GET /regia/portali`, `POST /regia/portali/{portale}`, `POST /regia/coda` (solo perito). Relazione e fatturazione (§3.14): `POST /regia/relazione/controlla`, `GET /regia/frasi`, `GET /regia/fatturazione`, `GET|POST|DELETE /regia/pratiche/{id}/fatturazione` (scrittura solo perito). Vedi [[Regia-Agenti-e-Tenant-Chiari]] |
| Delega agente | `routes_agent_bridge.py` | Token breve su una sola pratica, lettura sintetica e apertura di questioni; nessuna approvazione o scrittura operativa |
| Process jobs (Mac mini) | `routes_process_jobs.py` | Vedi [[04-Infrastruttura-e-Deploy]]. I job della Regia aggiungono fase, risorsa e livello |
| Pianificazione | `routes_planning.py`, `routes_reporting.py`, `routes_routing.py`, `routes_rubrica.py` | Agenda, reportistica, instradamento, rubrica contatti |
| Bignami | `routes_bignami.py` | Ponte verso lo schema Postgres `bignami` — vedi [[Altre-Web-App]] |
| Hub | `routes_hub_compat.py` | Compatibilità verso [[PerXHub]]. La posta Gmail del tenant arriva qui dopo `history.list`, avviata dal polling o da `POST /api/v1/emails/gmail/push`. Elenco e dettaglio mail espongono `attachmentsOnGmail` quando un allegato è rimasto su Gmail. `GET /vault/sinistri/{ref}/files` risponde `[]` se la pratica non è nel tenant: il Mac chiede anche i riferimenti locali a 7 cifre (`2508006`) che non sono in `claims` |

Per l'elenco esaustivo degli endpoint con verbo HTTP, vedi `backend/README.md` (mantenuto
aggiornato per l'uso pratico/setup; i concetti architetturali restano qui).

L'adattatore `backend/mcp/server.py` collega un client MCP locale stdio alla delega agente;
richiede un ambiente Python separato con `backend/mcp/requirements.txt` e il token temporaneo
in `PERX_AGENT_TOKEN`. Non è un endpoint MCP remoto né un'autenticazione OAuth per agenti.

## Modelli dati principali (`app/models/`)

Domini principali: `claim*` (sinistro, stato, eventi, assegnazioni, diario), `document*`
(documenti e versioni), `communication`, `email`, `internal_chat`, `portal*` (perimetro
assicurati, sessioni, notifiche, privacy), `videoperizia`, `case_task`, `process_job`,
`ai_*` (chat, prompt template + versioning, routing policy), `route_planning`, `inspection`,
`invitation`, `tenant`, `user*`, `role`, `audit_log`, `rubrica`, `compagnia`, `actor`,
`automation`, `device_token`, `platform_error_log`, `regia` (stati del tenant, workflow Chiari,
gruppi, revisioni, atti, questioni, regolario).

## Multi-tenant e platform admin

- Il default nel codice (`Settings`) è `SINGLE_TENANT_MODE=True`, ma `render.yaml` lo imposta
  esplicitamente a `False` in produzione: la piattaforma prod **non** è ristretta a un singolo
  tenant. Bootstrap del tenant singolo (uso locale/dev) via `scripts/bootstrap_single_tenant.py`;
  provisioning di un tenant reale via `scripts/bootstrap_tenant.py` (usato per Studio Randa, tenant
  `randa-srl` — vedi [[Altre-Web-App]]). Il tenant Chiari si prepara con
  `scripts/bootstrap_chiari.py` (prova a vuoto senza `--apply`) e le pratiche con
  `scripts/import_chiari_sinistri.py`, anch'esso in prova a vuoto finché non si passa `--apply`.
- **Platform admin** (`User.is_platform_admin=True`) ha accesso cross-tenant completo via
  `/api/v1/admin/*` (`routes_admin.py`, `routes_admin_errors.py`): tenant, settings (incluse le
  secret provider/AI), utenti, domain-routes, error log.
- **Snapshot del control plane** (2026-11-25): `GET /api/v1/admin/overview` restituisce in una
  sola risposta modalità single/multi-tenant, conteggi di tenant, utenti attivi, domain route ed
  errori aperti/critici, più l'inventario esplicito delle capability CRUD realmente supportate.
  La lista utenti è dichiarata read-only; il portale centrale non deve mostrare azioni che il
  backend non può ancora eseguire.
- **Tenant admin** (ruolo `admin_tenant`) è scoped al proprio tenant via `/api/v1/tenants/me/*`
  (`routes_tenants.py`) — bloccato esplicitamente da slug/domini/branding/secrets, che restano
  platform-admin-only anche da quell'endpoint.
- **Bridge per sistemi esterni** (2026-09-06, vedi [[06-Decisioni-e-Intenzioni-Future]]): tutte le
  route `/api/v1/admin/*` accettano, in alternativa al JWT platform-admin, un header
  `X-PerX-Admin-Key` verificato contro `PLATFORM_ADMIN_API_KEY` (dependency
  `require_platform_admin_or_api_key` in `app/core/security.py`) — usato dal portale PerX su
  `admin.pynkstudio.eu` (repo BePork). Non tocca `get_current_platform_admin`/`oauth2_scheme`
  esistenti.

## Error tracking (platform_error_log)

Introdotto il 2026-09-06, **solo per il backend cloud** — vedi
[[06-Decisioni-e-Intenzioni-Future]] per l'intenzione dichiarata di estenderlo a web app satellite,
app native e [[PerXHub]] (non ancora iniziato).

- Tabella `platform_error_log` (migrazione `038_platform_error_log`): `tenant_id` nullable,
  `source` (stringa libera, oggi sempre `"backend"`), `severity`, `message`, `stack_trace`,
  `path`/`method`/`status_code`, `context_json`, `resolved`/`resolved_at`/`resolved_by_user_id`.
- Popolata da un `@app.exception_handler(Exception)` globale in `app/main.py` su ogni eccezione non
  gestita (best-effort: un fallimento nella scrittura del log non altera la risposta 500).
- Esposta via `GET /api/v1/admin/errors` (filtri `tenant_id`/`severity`/`resolved`/`since`),
  `GET /api/v1/admin/errors/{id}`, `PATCH /api/v1/admin/errors/{id}` (segna risolto) —
  `app/api/v1/routes_admin_errors.py`, stessa auth di `routes_admin.py`.

## Aree di sviluppo recenti (da cronologia migrazioni)

Le revisioni Alembic più recenti indicano un focus su: **videoperizia** (sessioni, media,
location ping, consolidamento stato, disconnessione assicurato), **comunicazioni** (core +
estensioni e, con `045_perx_voice_pstn_mvp`, assegnazione DID/trunk e stato SIP LiveKit),
**device token/push**, **AI prompt versioning & routing runs**, **route planning** (CAT), **GDPR**
(portale e actor), **domain routing per le app web**. L'endpoint raw e firmato
`POST /api/v1/communications/livekit/webhook` è il solo ingresso PSTN: ricava il tenant dalla
numerazione/trunk provisionati, non dal client. Vedi [[Chiamate-PerX]] e
[[05-Stato-Sviluppo-e-Roadmap]].

---
Ultimo aggiornamento: 2026-11-27 (elenco file vault vuoto se la pratica non c’è)
