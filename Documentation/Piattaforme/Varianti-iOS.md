---
tags: [perx, piattaforma, ios]
updated: 2026-12-02
---

# Varianti iOS: PerX Lite e PerX per iPad

Due target Apple aggiuntivi rispetto all'[[PerX-App-Principale|app principale]], entrambi con
struttura interna analoga (`Models/`, `Services/`, `Views/`) ma perimetro di funzionalità più
ridotto.

## PerX Lite (`PerX Lite/`)

- Target pensato per iPhone, ~24 file Swift.
- Entry point `PerX_LiteApp.swift`, entitlements `PerX_Lite.entitlements`.
- Ha test dedicati: `PerX LiteTests/`, `PerX LiteUITests/`.

### Registro chiamate Lite (aggiornato 2026-12-03)

Le viste chiamate di Lite non contengono più dati mock/seed: lo storico viene dal backend
(`GET /api/v1/communications/call-log`, delta sync) tramite lo store condiviso
`SharedPush/CallLogSync.swift` (`CallLogStore`, cache per tenant+utente, polling 60 s).

- **Identità**: `AuthStore` espone `userId`/`tenantId` (persistiti per aprire subito la cache offline,
  rimossi al logout) e li passa a `LiteCallLog.configure(...)` (`Services/LiteCallLogTransport.swift`),
  che configura `CallLogStore` e `ContactSuggestionsClient` con l'adapter `CallLogHTTP` sopra
  `APIClient.getData`. `LiteCallLog.reset()` al logout; cambiando account la cache in memoria si svuota.
- **Trigger di sync** (`LiteCallLog.requestSync`): avvio e `scenePhase == .active`, ritorno della rete
  (`NWPathMonitor`), (ri)connessione SSE, eventi SSE `incoming_call` / `call_ended` / `call_log_changed`,
  push VoIP, azioni CallKit (risposta/fine), inizio/fine chiamata su questo dispositivo.
  Una chiamata risposta da un altro client (es. Mac) rende la riga "Risposta da un altro dispositivo".
- **UI** (`Views/CallListView.swift`, `CallLogRows.swift`, `CallLogPresentation.swift`, `DialerSheet.swift`):
  sezione "In arrivo" (ringing recenti, Rispondi/Rifiuta), storico raggruppato per giorno con filtri
  Tutte/Perse/Ricevute/Uscita, durata, pratica collegata, swipe "Richiama", pull-to-refresh,
  paginazione `loadOlder()`, stati caricamento/vuoto/errore/offline-con-cache; badge sulla tab
  Comunicazioni = `unseenMissedCount` (azzerato con `markMissedSeen()` all'apertura della lista).
- **Composizione numero**: la `DialerSheet` ha la modalità "Contatti" (suggerimenti da
  `GET /communications/contacts`: recenti, colleghi, rubrica, pratiche assegnate; ricerca con debounce
  300 ms) e il tastierino con suggerimenti inline; la chiamata usa `destination_type_hint`.
- La logica pura (filtri, esiti, raggruppamento, destinazioni) è in `CallLogPresentation` ed è
  coperta da `PerX LiteTests`.
- `Services/CommunicationDeviceIdentity.swift` replica per Lite l'identificativo di installazione di
  `Shared/Communication/CommunicationModels.swift` (non compilato dal target Lite), richiesto da
  `CallSessionAction.device_id`.

## PerX per iPad (`PerX per iPad/`)

- Viste e servizi specifici per l'esperienza iPad, ~46 file Swift.
- Entry point `PerX_iPadApp.swift`, con due set di entitlements (`PerX_iPad.entitlements`,
  `PerX_per_iPad.entitlements` — verificare quale sia quello attivo prima di modifiche ai
  permessi).
- Ha test dedicati: `PerX per iPadTests/`, `PerX per iPadUITests/`.

## Nota per chi sviluppa

PerX Lite e PerX per iPad ricevono le chiamate PSTN tramite PushKit e CallKit. L’azione
`answer` del backend assegna la risposta a un solo dispositivo e restituisce il token
LiveKit per la stanza esistente. PerX Lite riusa lo stesso percorso anche quando l’utente
risponde dal banner o dall’elenco in primo piano. Le due app dichiarano il motivo di accesso
al microfono. La ricezione a schermo bloccato richiede un token VoIP registrato e credenziali
APNs valide per l’ambiente e il bundle della build. Collaudo su dispositivo reale da eseguire.
Vedi [[Chiamate-PerX]].

Su iPhone, il dialer usa il token di `start` per collegare la stanza e pubblicare
il microfono. Il banner indica connessione, attesa o chiamata attiva in base allo stato
del partecipante SIP. La build registra nuovamente il token PushKit dopo il login
e usa l’ambiente APNs del profilo firmato. Le chiamate native coordinano l’audio
LiveKit con l’attivazione della sessione CallKit. Verificare anche la ricezione dopo
che iOS ha sospeso o terminato l’app. Lo swipe esplicito dall’app switcher può
impedire a iOS di riaprirla per un push fino al prossimo avvio.

Quando una funzionalità condivisa (es. sistema task, adapter, AI) viene modificata nell'app
principale, verificare se le due varianti la replicano e se vanno aggiornate di conseguenza:
al momento non risulta un modulo Swift Package condiviso dedicato oltre a `PerXCore/` — verificare
nel codice corrente prima di assumere parità di funzionalità tra i tre target.

---
Ultimo aggiornamento: 2026-12-02
