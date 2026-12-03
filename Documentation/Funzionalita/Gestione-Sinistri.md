---
tags: [perx, funzionalita, sinistri]
updated: 2026-12-02
---

# Gestione sinistri

Funzionalità centrale della piattaforma: copre l'intero ciclo di vita di un sinistro property,
dalla presa in carico alla chiusura pratica.

## Migrazione Chiari e Vittoria (2026-12-02)

Il mirror dell'account converte anche i vecchi codici Chiari negli stati PerX visualizzati dai
filtri e copia dal backend le date di incarico, assegnazione, invio/ritorno atto, revoca e
chiusura. Contatori e consuntivo usano lo stesso ambito dell'utente Google e del tenant attivi.
Le date assenti nella sorgente restano assenti: in particolare non si presume la data di
assegnazione da quella di incarico. Nel consuntivo, medie e durate dipendono quindi dalla
completezza dei dati disponibili.

I contatori degli stati si aggiornano anche quando il fetch Core Data riceve o modifica le
pratiche dopo la notifica del contesto e applicano lo stesso riconoscimento dell'assegnatario
della lista. La ricerca globale sospende i filtri solo quando contiene effettivamente testo.

Vittoria Assicurazioni è riconosciuta nel catalogo app e nella rubrica del tenant Chiari.
La fonte Chiari richiede atto e foto in chiusura, con eccezione per l'assenza di foto quando
il sopralluogo non è avvenuto; l'atto non è necessariamente firmato (negative e solleciti senza
risposta). La checklist app propone foto e atto: l'eccezione va ancora gestita nel contesto
della pratica, non è un automatismo di blocco. Nomenclatura, limiti e target Vittoria non
risultano definiti nella sorgente: i valori generici dell'app non sono prescrizioni della compagnia.
I target Vittoria non configurati non producono colori di valutazione nel consuntivo; nelle
impostazioni i valori generici sono segnalati come tali. I range generici continuano a influire
sulle statistiche filtrate per importo e non vanno considerati limiti ufficiali Vittoria.

Per riconciliare il database esistente, `import_chiari_sinistri.py --sync` mostra l'anteprima;
`--sync --validate` esegue le scritture in transazioni annullate; `--sync --apply` inserisce
solo pratiche nuove, aggiorna uno stato esistente solo se la data `stato_da.data` della fonte è
successiva all'ultima modifica PerX e non esiste una scelta manuale PerX, e integra solo date
e collegamenti compagnia mancanti. L'import storico senza `--sync` rimane sovrascrivente e non
va usato per sincronizzare pratiche già lavorate. I dossier non sono ancora copiati nel vault.
Il 2026-12-02 la sincronizzazione è stata applicata e verificata sul tenant Chiari: 309 pratiche,
di cui 258 chiuse; la rubrica Vittoria è associata a 308 pratiche e una pratica AXA resta distinta.

## Modello di stato

I sinistri seguono una macchina a stati con codici interni **`SVxxx`** (es. `SV052` sopralluogo da
fissare, `SV053` sopralluogo da concordare). Il portale assicurati non espone mai gli `SVxxx`
grezzi: li traduce in **macrostati** più leggibili per l'utente finale (vedi
[[Portal-Web-Assicurati]]).

Gli stati principali "umani" del ciclo di vita (documentati fin dal disegno originale del 2024 in
`Documentation/Workflow PerX.pdf` e `Documentation/Workflow PerX AI.pdf`, materiale di
riferimento conservato nel vault) sono:

`Da scaricare` (incarico ricevuto) → `Da gestire` (documenti verificati) → `In gestione`
(lavorazione attiva) → `Atto inviato` (in firma) → `Atto ricevuto` (atto firmato) → `Chiusa`
(concordata / non concordata).

Stati di attesa/deviazione, ognuno dei quali genera automaticamente un **task di sollecito a 7
giorni** così che nessuna pratica resti ferma senza un'azione pianificata:
`In Attesa Polizza`, `In Attesa Foto`, `In Attesa Documentazione`, `Revocato`.

### Automazioni sugli eventi mail (disegno originale, da verificare rispetto all'implementazione corrente)

- Mail di sollecito in ingresso → genera task di sollecito.
- Mail con documentazione/foto/polizza → rimuove il task di sollecito e genera task
  "documentazione pervenuta".
- Mail con richiesta di ricontatto → genera task "ricontatto".
- Mail con contestazione/richiesta chiarimenti sull'atto (stato `atto inviato`) → genera task
  "gestisci contestazione".
- Mail con atto firmato (stato `atto ricevuto`) → genera task "chiudere a sistema".
- Mail di incarico revocato → genera report dello stato di avanzamento e task "comunica report".
- Bozze di risposta generate dall'AI per le mail non automatiche, con approvazione/modifica
  dell'utente prima dell'invio; le impostazioni AI definiscono a quali tipi di mail rispondere in
  automatico. Vedi anche [[AI-Locale-e-Cloud]] (agente "Elettra").

### Fulminazione integrata (verifica automatica fenomeno elettrico)

Per i sinistri da fenomeno elettrico, PerX integra una verifica geospaziale automatica delle
scariche atmosferiche Cloud-to-Ground nei **10 km e 11 giorni** intorno a data/luogo del sinistro,
eseguita prima del sopralluogo (fonte: pitch deck `Documentation/Studio_Randa_Process_Deck.pptx`,
2026-06 — vedi anche [[Altre-Web-App]] per il contesto "Studio Randa").

### Authority check

La perizia elaborata include un controllo automatico ("authority check") e una verifica di
conformità ai protocolli della compagnia mandante prima dell'invio dell'atto: se l'importo
richiede un passaggio al controllore, il sistema lo segnala (fonte: stesso pitch deck).
Nell'app il segnale viene dal [[Motore-di-Stima]]: oltre la soglia configurabile (default
5.000,00 €), per i non concordati e per i negativi serve la relazione completa.

## Perizia e stima

La perizia si compila in pagine (Perxia → Quadro contrattuale → Elaborato Calcoli → Relazione
peritale → Riepilogo → Atto). Dal 2026-11-26 tutti gli importi vengono dal [[Motore-di-Stima]]
deterministico (porting del motore del perito, Decimal al centesimo): voci escluse con motivo,
richiesta da giustificativo, somme assicurate per partita, franchigia/scoperto/massimale,
arrotondamento entro ±100 €, esiti (concordato, non concordato, negativo, danno non accertato),
scomposizione richiesto → accertato → liquidabile, revisioni con approvazione e hash economico,
verifica dell'importo dell'atto firmato.

## Componenti coinvolti

- **App PerX principale**: gestione completa della pratica (`Views/Sinistri/` con sotto-sezioni
  `Perizia`, `ElaboratoCalcoli`, `Detail`, `Cartella`; `Services/Claims/`, motore in
  `Services/Claims/Stima/`). Vedi [[PerX-App-Principale]] e [[Motore-di-Stima]].
- **Backend**: `routes_claims.py` (CRUD sinistro, transizioni di stato, timeline eventi),
  `routes_actors.py`, `routes_documents.py`, `routes_folder_packages.py`,
  `routes_attachments.py`, `routes_diary.py` (diario di lavorazione), `routes_inspections.py`
  (sopralluoghi). Modelli: `claim.py`, `claim_state.py`, `claim_event.py`,
  `claim_assignment.py`, `claim_diary_entry.py`, `claim_folder.py`, `claim_photo_analysis.py`.
  Vedi [[Backend-Cloud-API]].
- **PerXHub**: vault documentale su filesystem per i file del sinistro, organizzato per
  riferimento pratica (`da_mail/`, `da_whatsapp/`, `documenti/`, `perizia/`, `atti/`, `gestione/`,
  `_export/`). Vedi [[PerXHub]].
- **Portale assicurati**: dashboard, timeline, documenti, IBAN, chat, firma atto — vedi
  [[Portal-Web-Assicurati]].
- **CAT Dispatcher**: assegnazione del perito/CAT più adatto per zona, gestione appuntamenti di
  sopralluogo — vedi [[CatDispatcher]].

## Endpoint principali (sintesi)

- `GET/POST /api/v1/claims`, `GET/PUT /api/v1/claims/{id}`
- `POST /api/v1/claims/{id}/state-transitions`
- `GET /api/v1/claims/{id}/events` (timeline)

Elenco completo → [[Backend-Cloud-API]] / `backend/README.md`.

## Analisi AI su sinistro

`claim_photo_analysis.py` e i servizi in `Services/AI/` (lato app) e `routes_ai_chat.py` /
`routes_ai_prompts.py` (lato backend) supportano analisi assistita da AI su foto e comunicazioni
legate al sinistro (es. job `local_ai.diary_entry_analysis` accodato per comunicazioni/allegati).
Vedi [[AI-Locale-e-Cloud]].

---
Ultimo aggiornamento: 2026-12-02
