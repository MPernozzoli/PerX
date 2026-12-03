---
tags: [perx, funzionalita, comunicazioni, telefonia]
updated: 2026-12-02
---

# Chiamate PerX: telefonia SIP e flusso multidispositivo

> [!note] Stato al 2026-12-02
> Il primo MVP macOS usa LiveKit SIP per le chiamate PSTN. Il backend è attivo su Render alla revisione `bd7db51`, che corregge la risoluzione del DID inbound privo di `+`. Le chiamate in uscita funzionano secondo il collaudo dell’utente. Lo squillo sul Mac resta da verificare con una nuova chiamata in ingresso.

## Obiettivo e componenti esistenti

Estendere [[Comunicazioni]] con telefonate da e verso la rete pubblica (PSTN). Voce interna, video interno e telefonia devono usare lo stesso ciclo di vita, stato, storico e controlli dove applicabile; SIP è un adattatore di trasporto, non un secondo sistema di chiamate. Preservare il flusso [[Videoperizia]] per gli assicurati.

Flussi effettivi mappati: `SharedPush/CallSessionShared.swift`, `CallProviderShared.swift` (CallKit su iOS/iPadOS), `MacCallNotifier.swift`, `PerX/Services/Windows/CallWindowManager.swift`, le viste chiamate di PerX Lite, `routes_communications.py`, `communication_service.py`, `livekit_token_service.py`, modelli di sessioni/chiamate e i canali device push/SSE. L'MVP estende questi punti senza introdurre un client DIDWW: il backend controlla LiveKit SIP e i client Apple ricevono solo un token LiveKit limitato alla room della chiamata.

## MVP: squillo e risposta comuni

- **Tutte le chiamate entranti** rivolte all'utente: voce interna, video interno e PSTN. Mostrare lo squillo in parallelo su tutti i dispositivi compatibili e autorizzati dello stesso utente e tenant. Collaudare iPhone (anche bloccato/in background) e Mac (anche in background o con finestra principale chiusa se supportato). Per iPad/web e altri client, verificare capacità e limiti prima di dichiarare supporto. Su iOS usare PushKit/CallKit coerentemente con le policy della piattaforma; su macOS riusare notifiche e UI locali. Non promettere ricezione su dispositivi offline o in stati non supportati.
- Separare l'ID stabile di sessione/chiamata, l'utente destinatario e l'identità del dispositivo attivo. Il backend assegna la risposta atomicamente al primo dispositivo autorizzato; retry sul vincitore idempotenti, risposta tardiva informativa, nessun accesso alla conferenza come secondo dispositivo rispondente. Non basare la garanzia sulla sola UI o sull'identità LiveKit.
- Propagare l'esito agli altri dispositivi, inclusi quelli in background mediante canali compatibili con l'OS: fermare squillo e UI nativa, aggiornare a «Risposta su un altro dispositivo», non «Chiamata persa» e non terminare la sessione del vincitore. Riconciliare lo stato dopo risveglio/riconnessione, anche con eventi in ritardo o fuori ordine.
- Distinguere silenziamento locale, rifiuto globale, annullamento del chiamante, timeout, dispositivo irraggiungibile, risposta assegnata e media effettivamente connessi. Un evento LiveKit non è automaticamente la decisione del perito di rispondere.

## MVP: telefonia DIDWW e LiveKit

| Elemento | Configurazione iniziale |
| --- | --- |
| Numero geografico | +39 02 12345678 (E.164: `+390212345678`, zero del prefisso preservato) |
| Assegnazione | Tenant Chiari, `perito@studio.example`; abilitazione prevista inbound e outbound, caller ID outbound uguale al DID |
| DIDWW | Trunk SIP inbound con DID assegnato e trunk SIP outbound |
| LiveKit | Trunk SIP inbound e outbound, dispatch rule Individual con prefisso `pstn-inbound-` |
| Trasporto SIP | TLS/SRTP secondo configurazione riportata; verificare negoziazione e tracce prima del rilascio |

**Inbound:** rete pubblica → DIDWW → LiveKit SIP → room dedicata → client PerX via WebRTC. Il backend verifica la firma degli eventi LiveKit, risolve trunk e numero chiamato, poi tenant e assegnatario; registra la chiamata e usa il flusso comune di notifica. Deduplicare e riconciliare gli eventi ritardati o fuori ordine. Verificare quale segnale è disponibile *prima* della risposta e non usare l'ingresso nella room come prova di risposta. LiveKit documenta che lo stato SIP inbound passa da `ringing` ad `active` quando il partecipante SIP si sottoscrive a una traccia audio remota: controllare che le tracce in pre-risposta non alterino lo squillo. Verificare end-to-end ringing, early media, risposta SIP, insuccessi e inizio fatturazione con DIDWW.

**Outbound:** client PerX → LiveKit/WebRTC → `CreateSIPParticipant` lato server → trunk DIDWW → rete pubblica. Prevedere tastierino, inserimento numeri, ricerca/contatti, click-to-call dal sinistro e dalla rubrica, storico, richiamata e DTMF. Il server valida numero, assegnatario e destinazione, applica limiti antiabuso e decide trunk e caller ID; mai fidarsi di questi valori dal client. Non offrire la linea come sostituto delle chiamate di emergenza.

**Provisioning:** risolvere tenant e utente su ID interni immutabili con assegnazione persistente, idempotente e isolata per tenant; fallire se assenti/ambigui. L'e-mail identifica il record iniziale, non è una regola hardcoded. Tenere configurazione e ID reali dei trunk lato server; non inventare ID, duplicare le risorse o esporre credenziali SIP. Tenere distinti numero, assegnazione, provider, stato, direzioni abilitate e instradamento. Più linee, numeri condivisi, code e gruppi di risposta sono estensioni future, non prerequisiti dell'MVP.

## Implementazione MVP macOS (2026-12-02)

Il profilo Chiari abilita la scheda **Comunicazioni → Chiamate** anche con il vecchio flag disattivato nelle impostazioni salvate. Il backend applica la stessa regola alla capability `chiamate_perx`. La vista Ibrida rimane riservata al profilo Studio. L'accesso alla linea PSTN richiede il provisioning del DID assegnato.

### Confine e flusso realizzato

1. `POST /api/v1/communications/start` riconosce una destinazione `external_phone`, normalizza il numero in E.164 (Italia per default, internazionale disabilitato), ricava il DID e il trunk outbound dall'assegnazione persistente del chiamante e crea sessione, chiamata e partecipanti PerX prima della richiesta provider.
2. `PerXVoicePSTNService` usa `CreateSIPParticipant` del solo SDK server-side LiveKit. DIDWW resta configurato dietro i trunk LiveKit; nessun client riceve credenziali SIP, trunk ID o caller ID arbitrario.
3. La risposta restituisce il token scoped alla room: la finestra flottante macOS esistente pubblica il microfono, mantiene il ringback finché l'attributo `sip.callStatus` non è `active`/`automation` e chiude il partecipante SIP quando l'utente termina la chiamata.
4. `POST /api/v1/communications/livekit/webhook` legge il corpo raw, verifica il JWT firmato LiveKit e deduplica l'evento. Per l'inbound usa soltanto numero DID e trunk dall'evento per trovare **un'unica** assegnazione PerX; quindi crea sessione `ringing`, risolve il contatto già noto e attiva push/SSE e il polling Mac.
5. La prima azione `answer` aggiorna condizionatamente la sessione da `pending`/`ringing` ad `active`, memorizzando utente e istante della presa. Una richiesta concorrente non riceve il token LiveKit. L'MVP assicura l'arbitraggio fra richieste; l'idempotenza di retry per il singolo dispositivo e il trasferimento fra dispositivi sono successivi.

La migrazione `045_perx_voice_pstn_mvp` aggiunge i riferimenti SIP, l'assegnazione del DID, trunk inbound/outbound, stato attivo e dati di presa risposta. I test backend verificano E.164 italiano, policy outbound e parsing dei metadati SIP; l'integrazione con provider richiede il collaudo reale seguente.

### Attivazione controllata

Il Mac mostra «Chiamata telefonica» per una destinazione PSTN, anche quando il trasporto multimediale è LiveKit. Il backend conserva il prefisso internazionale del chiamante ricevuto da SIP senza aggiungere un secondo prefisso italiano.

La finestra chiamata Mac sostituisce la sessione precedente usando l’ID di sessione e isola la chiusura ritardata. In fase di collegamento, rileva anche l’uscita del chiamante dalla stanza prima che la chiamata diventi attiva.

Su Mac, Rispondi apre la stanza già assegnata alla chiamata, dalla finestra e dalla notifica. Il client richiede l’accesso al microfono, verifica la pubblicazione dell’audio e, per l’ingresso, attende il collegamento senza riprodurre il tono di uscita.

Gli eventi SIP si associano alla stanza LiveKit della chiamata. L’identità del partecipante può essere uguale in stanze diverse e quindi non identifica una telefonata ripetuta.

Il primo tentativo dopo la correzione del DID ha creato una sessione inbound sul backend, mentre il polling Mac ha ricevuto HTTP 401. Il client ora rinnova la sessione SSO prima di riprovare e legge gli orari delle chiamate con o senza frazioni di secondo. La correzione richiede una nuova build Mac.

Il routing inbound riconosce anche il DID internazionale senza `+` inviato da LiveKit. Richiede il trunk firmato corrispondente e un’unica numerazione abilitata.

Il 2026-12-02 è stato creato il webhook firmato «PerX Voice» nel progetto LiveKit PerX. Il backend risponde con HTTP 401 a una richiesta priva di firma. La consegna di un evento firmato e lo squillo sul Mac si verificano con una nuova chiamata in ingresso.

1. Configurare il DID DIDWW e i trunk/dispatch rule LiveKit esternamente; abilitare i webhook LiveKit verso `POST /api/v1/communications/livekit/webhook` con la stessa API key/secret impostata sul backend. Non inserire mai credenziali DIDWW nell'app o nel database PerX.
2. Applicare `alembic upgrade head`, quindi impostare `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `PSTN_DEFAULT_REGION=IT` e, solo se approvato, `PSTN_ALLOW_INTERNATIONAL=True` nel deployment backend.
3. Eseguire prima la prova a vuoto, poi la scrittura idempotente con gli ID effettivi dei trunk:

```bash
cd backend
.venv/bin/python scripts/provision_chiari_voice.py \
  --inbound-livekit-trunk-id ST_reale_inbound \
  --outbound-livekit-trunk-id ST_reale_outbound

.venv/bin/python scripts/provision_chiari_voice.py \
  --inbound-livekit-trunk-id ST_reale_inbound \
  --outbound-livekit-trunk-id ST_reale_outbound --apply
```

Lo script cerca il tenant `chiari` e l'utente indicati con `--user-email` al momento dell'esecuzione e aggiorna la riga `(tenant_id, numero)` del `--number` (E.164). Mail e numero non sono più valori predefiniti: vanno passati come argomenti (negli esempi: `perito@studio.example`, `+390212345678`). Il provisioning è stato applicato e verificato il 2026-12-02.

### Limiti espliciti del primo MVP

L’estensione iOS usa PushKit per risvegliare il client e CallKit per presentare lo squillo e i controlli nativi anche a schermo bloccato. L’azione Rispondi usa il token di sessione restituito dal backend. In uscita il client usa il token restituito all’avvio per collegarsi alla stanza e pubblicare il microfono. Il backend invia le notifiche PSTN come chiamate audio con scadenza APNs immediata, scegliendo sandbox o produzione dall’ambiente registrato per ciascun token VoIP. Il collaudo richiede una build firmata, un token VoIP registrato e credenziali APNs abilitate sul backend.

- Da verificare con LiveKit/DIDWW reali: arrivo del webhook in fase `ringing`, early media, audio bidirezionale, chiusura SIP, caller ID e tariffazione. L'implementazione non dichiara questi esiti senza prova sulla linea.
- Il polling/notification flow Mac già esistente è usato; iOS e l'arbitraggio completo per identità di dispositivo non sono parte del collaudo MVP richiesto qui.
- DTMF, trasferimento, hold, registrazione, trascrizione, associazione/modifica di sinistro e voce di diario restano fuori dal primo MVP; non sono simulati come funzionalità complete.

## MVP: anagrafiche, sinistro, diario

1. **Identificare l'interlocutore.** Normalizzare il numero; cercare solo fra recapiti autorizzati del tenant. Se il match è univoco mostrare nome dell'assicurato, agente o agenzia (anche altri contatti quando disponibili). Se assente o ambiguo, mostrare il numero e non attribuire arbitrariamente un'identità.
2. **Suggerire un sinistro, senza abbinarlo.** Esempi: unica pratica in carico per il contatto/agenzia, corrispondenza o telefonate recenti già abbinate, attività recente (invio atto, chiusura). Mostrare «Probabilmente per il sinistro {numero}» solo se gli indizi sono sufficienti; con più candidati plausibili non sceglierne uno d'ufficio. Non riusare suggerimenti non confermati come evidenza. La ricerca di contesto non deve ritardare lo squillo.
3. **Associare esplicitamente.** Una chiamata avviata dalla scheda acquisisce il contesto esplicito, modificabile. Per gli altri casi, dallo storico Chiamate o dalla UI durante/dopo la chiamata poter confermare, assegnare, correggere e rimuovere l'abbinamento, anche quando si torna sulla chiamata più tardi. Autorizzare l'accesso al fascicolo anche lato server.
4. **Scrivere nel diario.** Conservare nello storico ogni chiamata, collegata o no, e una nota manuale sul contenuto anche prima di abbinarla. Una chiamata associata deve generare una sola voce di diario con direzione, data/ora, interlocutore, esito, durata quando disponibile e nota manuale. Un semplice suggerimento non genera voci. Retry, modifica della nota e riabbinamento non producono duplicati; il riabbinamento aggiorna la proiezione sui fascicoli senza lasciare una voce attribuita al sinistro sbagliato e conserva la tracciabilità delle modifiche.

La UI non deve bloccare la consultazione delle pratiche: riusare controlli e finestra/banner esistenti, con nome/numero, suggerimento eventuale, stato, durata, mute e dispositivi audio; aggiungere DTMF solo quando applicabile. Ridurre i dati esposti su schermo bloccato, nelle notifiche e nei log.

## Collaudo prima del rilascio

- **Prima milestone: voce interna, video interno e PSTN inbound, ciascuna separatamente.** iPhone bloccato + Mac aperto, entrambi squillano; rispondere da iPhone e poi, in una prova distinta, da Mac. Provare due risposte quasi simultanee e confermare un solo vincitore, audio bidirezionale (e video per la chiamata interna video), UI chiusa sull'altro e una sola voce nello storico. Ripetere con Mac in background/finestra chiusa nei limiti supportati.
- Provare annullamento prima della risposta, rifiuto locale e globale, timeout, riconnessione, dispositivo offline, eventi duplicati/fuori ordine e nessun dato visibile cross-tenant. In PSTN verificare anche squillo percepito, supervisione, nessuna risposta anticipata involontaria, caller ID in uscita, DTMF e chiusura della tratta.
- Provare numero ignoto, contatto noto, agenzia con più pratiche, click-to-call da un fascicolo, abbinamento a posteriori, riabbinamento e aggiornamento della nota senza duplicati. Tenere distinti test automatici, prove su dispositivi reali e verifica di provisioning/fatturazione col provider.

## TODO post-MVP

### Esito PSTN del rifiuto

- [ ] Verificare il codice SIP restituito da LiveKit e quello inoltrato da DIDWW dopo **Rifiuta** prima della risposta. Nel collaudo del 2026-12-02 l’iPhone chiamante mostrava «Errore di chiamata». Valutare se l’integrazione permette di segnalare il rifiuto come occupato e collaudare un nuovo tentativo dalla rete mobile.

### Trasferire una chiamata in corso iPhone ↔ Mac

Valido per voce e video interni e per telefonate inbound/outbound. Offrire «Continua qui» a un dispositivo autorizzato dello stesso utente. Collegarlo alla stessa room con identità LiveKit distinte durante il passaggio, senza pubblicare media fino al momento del cambio. Il backend coordina il trasferimento del dispositivo attivo; una sola sorgente microfono/camera per utente, minima interruzione, e rollback sul dispositivo di origine se la destinazione non è pronta. Non riusare la stessa identità LiveKit per il precollegamento: una seconda connessione con la stessa identità scollega la prima.

Mantenere ID, durata, abbinamento e diario. Per PSTN preservare il partecipante SIP: nessuna nuova chiamata e nessun riaggancio per effetto del cambio dispositivo. Il distacco del client di origine non deve eseguire il termine globale. Collaudare entrambe le direzioni, fallimento e doppia richiesta. Apple Handoff (`NSUserActivity`) può aprire l'attività sul dispositivo di destinazione; CallKit integra l'interfaccia di sistema. Il passaggio effettivo di audio/video resta responsabilità di PerX e LiveKit. Prima il pulsante in app, poi eventuale Handoff nativo. Nell'MVP preparare soltanto la separazione fra chiamata, utente e dispositivo.

### Trascrizione e riassunto nel diario

Valutare acquisizione/trascrizione e riassunto AI proposto per la voce di diario, eventualmente inseribile automaticamente dopo le decisioni di prodotto e privacy. Non abilitare registrazione o trascrizione nell'MVP. Servono verifica di informativa e base giuridica, minimizzazione, accessi e conservazione, nonché revisione del perito e distinzione chiara fra nota manuale e contenuto generato.

## Riferimenti

- [LiveKit: partecipante SIP e stati](https://docs.livekit.io/reference/telephony/sip-participant/)
- [LiveKit: trunk inbound](https://docs.livekit.io/telephony/accepting-calls/inbound-trunk/), [API SIP](https://docs.livekit.io/reference/telephony/sip-api/), [eventi e webhook](https://docs.livekit.io/intro/basics/rooms-participants-tracks/webhooks-events/)
- [LiveKit: identità dei partecipanti](https://docs.livekit.io/intro/basics/rooms-participants-tracks/participants/)
- [Apple: implementare Handoff](https://developer.apple.com/documentation/foundation/implementing-handoff-in-your-app), [CallKit](https://developer.apple.com/documentation/callkit)

---
Ultimo aggiornamento: 2026-12-02
