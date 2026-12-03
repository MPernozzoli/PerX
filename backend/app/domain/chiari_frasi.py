"""Catalogo delle frasi del perito (studio Chiari) usate dal motore di stima: negative, riserve, casi limite, rivalsa,
comunicazioni. Porting di `frasi.py` di Sinistri Chiari (2026-12-03), solo dati e funzioni pure.

Il motore sceglie il testo dal codice; il modello non scrive frasi libere. Le frasi sono dello studio: se serviranno a
più studi vanno spostate in configurazione per tenant (vedi Documentazione, Decisioni).
"""
from __future__ import annotations

# ───────────────────────────── Negative ─────────────────────────────
# verifiche: cosa si è verificato e perché non si indennizza (1.3 e nota ReClaim). Le frasi di apertura (sopralluogo
#            sì/no, beni visionati) le mette il motore; qui solo la conclusione tecnica.
# riserva:   il motivo, da leggere dopo «Si eleva formale motivata riserva a favore della compagnia assicuratrice in quanto».
#            Minuscolo, senza punto finale (nell'atto segue «…ha contestato, perché»).
# accomp:    testo per l'accompagnatoria dell'atto conservativo (verso agenzia/assicurato: sobrio, niente importi o criteri).
# documentale: variante per perizia senza sopralluogo (istruttoria documentale).
NEGATIVE = {
    "no_fenomeno_elettrico": {
        "titolo": "Non riconducibile a fenomeno elettrico",
        "verifiche": "Dalle verifiche tecniche effettuate (visive, strumentali, funzionali) non riteniamo siano emersi elementi per poter ricondurre il lamentato danno ad un fenomeno elettrico.",
        "documentale": "Sulla base di quanto emerso (documentazione fotografica e giustificativi acquisiti) non riteniamo siano emersi elementi per poter ricondurre il lamentato danno ad un fenomeno elettrico.",
        "riserva": "non sono emersi danni riconducibili alle condizioni della Garanzia Fenomeno elettrico",
        "accomp": "Dalle verifiche effettuate non sono emersi elementi per poter ricondurre il danno lamentato ad un fenomeno elettrico.",
    },
    "cause_esterne": {
        "titolo": "Non riconducibile a fenomeno elettrico (concorso di cause esterne)",
        "verifiche": "Dalle verifiche tecniche effettuate (visive, strumentali, funzionali) non riteniamo siano emersi elementi per poter ricondurre il lamentato danno ad un fenomeno elettrico con il concorso di cause esterne.",
        "documentale": "Sulla base di quanto emerso (documentazione fotografica e giustificativi acquisiti) non riteniamo siano emersi elementi per poter ricondurre il lamentato danno ad un fenomeno elettrico con il concorso di cause esterne.",
        "riserva": "non sono emersi elementi per poter ricondurre il lamentato danno ad un fenomeno elettrico con il concorso di cause esterne",
        "accomp": "Dalle verifiche effettuate non sono emersi elementi per poter ricondurre il danno lamentato ad un fenomeno elettrico con il concorso di cause esterne.",
    },
    "non_danneggiamento": {
        "titolo": "Dimostrato non danneggiamento da fenomeno elettrico",
        "verifiche": "Dalle verifiche tecniche effettuate è risultato dimostrato che il lamentato danno non è stato causato da un fenomeno elettrico.",
        "riserva": "dalle verifiche tecniche effettuate è risultato dimostrato che il lamentato danno non è stato causato da un fenomeno elettrico",
        "accomp": "Dalle verifiche effettuate è risultato che il danno lamentato non è stato causato da un fenomeno elettrico.",
    },
    "no_residui": {
        "titolo": "Residui del sinistro non conservati",
        "verifiche": "Al sopralluogo abbiamo preso visione del bene oggetto del sinistro già ripristinato ma non ci è stato mostrato alcun residuo di tale ripristino. Evidenziamo che la mancanza dei residui del sinistro non ci permette di dare indicazioni circa l'origine e la natura del lamentato danno e non ci permette quindi di esprimerci in merito allo stesso.",
        "documentale": "Evidenziamo che la mancanza dei residui del sinistro non ci permette di dare indicazioni circa l'origine e la natura del lamentato danno e non ci permette quindi di esprimerci in merito allo stesso.",
        "riserva": "l'Assicurato non ha mantenuto i residui del sinistro",
        "accomp": "Non essendo stati conservati i residui del sinistro non è stato possibile verificare l'origine e la natura del danno lamentato.",
        "apertura_propria": True,   # il testo contiene già «preso visione»: il motore non aggiunge la sua apertura
    },
    "sopralluogo_non_disponibile": {
        "titolo": "Assicurato non disponibile al sopralluogo",
        "verifiche": "Non è stato possibile esprimerci in quanto l'Assicurato non si è reso disponibile per un sopralluogo per visionare la totalità dei residui del sinistro.",
        "riserva": "l'Assicurato non si è reso disponibile per un sopralluogo per visionare la totalità dei residui del sinistro",
        "accomp": "Non essendoci stata la disponibilità dell'Assicurato al sopralluogo non è stato possibile visionare i residui del sinistro.",
        "senza_sopralluogo": True,
    },
    "nessun_riscontro": {
        "titolo": "Nessun riscontro alle richieste di contatto",
        "verifiche": "Nonostante i ripetuti tentativi di contatto non abbiamo ricevuto alcun riscontro da parte dell'Assicurato alle nostre richieste: non è stato quindi possibile svolgere le verifiche peritali.",
        "riserva": "nonostante i ripetuti tentativi di contatto non abbiamo ricevuto alcun riscontro da parte dell'Assicurato e non è stato possibile svolgere le verifiche peritali",
        "accomp": "Non avendo ricevuto riscontro alle nostre richieste di contatto non è stato possibile svolgere le verifiche peritali.",
        "senza_sopralluogo": True,
    },
    "chiusura_senza_seguito": {
        "titolo": "Assicurato chiede la chiusura senza seguito",
        "verifiche": "L'Assicurato ha comunicato di non voler dare seguito alla richiesta di risarcimento e ha chiesto la chiusura del sinistro senza seguito.",
        "riserva": "l'Assicurato ha chiesto la chiusura del sinistro senza seguito",
        "accomp": "L'Assicurato ha chiesto la chiusura del sinistro senza seguito.",
        "senza_sopralluogo": True,
    },
    "chiusura_richiesta_da_familiare": {
        # sopralluogo fatto, nessun bene denunciato né riscontrato, la figlia chiede per mail la chiusura
        "titolo": "Nessun bene danneggiato denunciato né riscontrato; chiusura richiesta da un familiare",
        "verifiche": "Non sono stati denunciati né riscontrati beni danneggiati da fenomeno elettrico e un familiare dell'Assicurato ha comunicato per iscritto di richiedere la chiusura del sinistro.",
        "riserva": "non sono stati denunciati né riscontrati beni danneggiati da fenomeno elettrico e un familiare dell'Assicurato ha richiesto la chiusura del sinistro",
        "accomp": "Non sono stati denunciati né riscontrati beni danneggiati da fenomeno elettrico ed è stata richiesta la chiusura del sinistro.",
        "senza_beni": True,   # nessun bene denunciato: niente «prendendo visione del bene…» e chiusura «nessun danno indennizzabile»
    },
    "garanzia_non_sottoscritta": {
        "titolo": "Garanzia Fenomeno elettrico non sottoscritta",
        "verifiche": "Dalla verifica del contratto la Garanzia Fenomeno elettrico non risulta sottoscritta con la Polizza in oggetto.",
        "riserva": "la Garanzia Fenomeno elettrico non risulta sottoscritta nel contratto di Polizza",
        "accomp": "La Garanzia Fenomeno elettrico non risulta sottoscritta con la Polizza in oggetto.",
    },
    "bene_non_fabbricato": {
        "titolo": "Bene non rientrante nella partita Fabbricato",
        "verifiche": "Il bene oggetto del sinistro non rientra nella definizione di Fabbricato assicurata con la Polizza in oggetto.",
        "riserva": "il bene oggetto del sinistro è un bene non rientrante all'interno della definizione di FABBRICATO la cui Partita è assicurata con la Polizza in oggetto",
        "accomp": "Il bene oggetto del sinistro non rientra nella definizione di Fabbricato assicurata con la Polizza in oggetto.",
    },
    "bene_non_contenuto": {
        "titolo": "Bene non rientrante nella partita Contenuto",
        "verifiche": "Il bene oggetto del sinistro non rientra nella definizione di Contenuto assicurata con la Polizza in oggetto.",
        "riserva": "il bene oggetto del sinistro è un bene non rientrante all'interno della definizione di CONTENUTO la cui Partita è assicurata con la Polizza in oggetto",
        "accomp": "Il bene oggetto del sinistro non rientra nella definizione di Contenuto assicurata con la Polizza in oggetto.",
    },
    "bene_fabbricato_garanzia_solo_contenuto": {
        # caso caldaia / impianti: bene di Fabbricato, FE operante solo sul Contenuto (testo «NO GARANZIA FENOMENO ELETTRICO»)
        "titolo": "Bene di Fabbricato, garanzia FE operante solo sul Contenuto",
        "verifiche": "Il bene danneggiato non rientra all'interno della definizione di Contenuto, la cui Partita è assicurata con la Polizza in oggetto: rientra infatti nella definizione di Fabbricato (impianti e installazioni considerate immobili per natura e destinazione). La Garanzia aggiuntiva Fenomeni elettrici, che copre i danni da correnti, scariche e altri fenomeni elettrici a impianti e apparecchi elettrici ed elettronici, è operante solo se è indicato il relativo Premio nella scheda di Polizza (solo il Contenuto nel caso in oggetto).",
        "riserva": "il bene oggetto del sinistro è un bene non rientrante all'interno della definizione di CONTENUTO la cui Partita è assicurata con la Polizza in oggetto, rientrando nella definizione di FABBRICATO per il quale non è operante la Garanzia Fenomeni elettrici",
        "accomp": ("Evidenziamo che il bene danneggiato è un bene non rientrante all'interno della definizione di Contenuto, la cui Partita è assicurata con la Polizza in oggetto. "
                   "Infatti il bene danneggiato rientra nella definizione di Fabbricato (impianti e installazioni considerate immobili per natura e destinazione). "
                   "La Garanzia aggiuntiva Fenomeni elettrici, che copre i danni da correnti, scariche e altri fenomeni elettrici a impianti e apparecchi elettrici ed elettronici, "
                   "è operante solo se è indicato il relativo Premio nella scheda di Polizza (solo il Contenuto nel caso in oggetto)."),
    },
    "fabbricato_non_assicurato_conduttore": {
        # testo Unipol (Fenomeno elettrico ed elettronica): inquilino, partita Fabbricato non assicurata, proprietario delle mura
        "titolo": "Bene di Fabbricato non assicurato (conduttore, proprietario delle mura)",
        "verifiche": ("Il danno lamentato non risulta indennizzabile in quanto il bene oggetto del sinistro risulta rientrante all'interno della definizione di Fabbricato, la cui Partita non è assicurata con la Polizza in oggetto. "
                      "Precisiamo che non è stato possibile considerare il lamentato danno a tale bene indennizzabile all'interno della Partita Contenuto, come miglioria apportata al Fabbricato dal Conduttore, in quanto l'Assicurato è proprietario delle mura."),
        "riserva": "il bene oggetto del sinistro rientra nella definizione di FABBRICATO la cui Partita non è assicurata con la Polizza in oggetto e non è considerabile come miglioria apportata al Fabbricato dal conduttore, essendo l'Assicurato proprietario delle mura",
        "accomp": ("Osserviamo che, come da indicazioni del Vs. Ufficio Sinistri, il lamentato danno non risulta indennizzabile in quanto il bene oggetto del sinistro risulta rientrante all'interno della definizione di Fabbricato, la cui Partita non è assicurata con la Polizza in oggetto. "
                   "Precisiamo che non è stato possibile considerare il lamentato danno a tale bene indennizzabile all'interno della Partita Contenuto, come miglioria apportata al Fabbricato dal Conduttore, in quanto l'Assicurato è proprietario delle mura."),
    },
    "rischio_locativo": {
        "titolo": "Bene di Fabbricato assicurato solo come Rischio Locativo",
        "verifiche": "Il bene oggetto del sinistro rientra nella definizione di Fabbricato, che nel caso in oggetto viene assicurato solo come Rischio Locativo. Non essendo il bene considerabile una addizione e miglioria apportata dal locatario al Fabbricato tenuto in locazione, il danno non risulta coperto dalla Garanzia Fenomeno elettrico.",
        "riserva": "il bene oggetto del sinistro rientra nella definizione di FABBRICATO che viene assicurato solo come Rischio Locativo; non essendo il bene considerabile una addizione e miglioria apportata dal locatario al Fabbricato tenuto in locazione, il danno non risulta coperto dalla Garanzia Fenomeno elettrico",
        "accomp": "Il bene oggetto del sinistro rientra nella definizione di Fabbricato, assicurato nel caso in oggetto solo come Rischio Locativo, e non risulta una addizione e miglioria apportata dal locatario: il danno non risulta coperto dalla Garanzia Fenomeno elettrico.",
    },
    "sotto_franchigia": {
        "titolo": "Danno assorbito dalla franchigia",
        "verifiche": "Dalle verifiche tecniche effettuate riteniamo il lamentato danno riconducibile ad un fenomeno elettrico. Il danno stimato risulta tuttavia assorbito dalla franchigia contrattuale prevista dalle Condizioni di Polizza.",
        "riserva": "il danno stimato risulta assorbito dalla franchigia contrattuale prevista dalle Condizioni di Polizza",
        "accomp": "Il danno risulta assorbito dalla franchigia contrattuale prevista dalle condizioni di Polizza.",
        "conclusioni": ("A seguito di quanto emerso abbiamo proceduto a comunicare l'esito peritale all'Agenzia di portafoglio al fine di poter informare direttamente il proprio Assicurato. "
                        "Abbiamo altresì provveduto ad inviare alla stessa un atto di accertamento del danno per un importo di € 0,00. In considerazione del fatto che tale atto, con ogni probabilità, "
                        "non tornerà sottoscritto siamo a relazionarVi in merito senza attendere oltre. Provvederemo a caricare l'atto eventualmente sottoscritto a portale non appena dovesse pervenire ai nostri uffici."),
    },
    "ubicazione_non_assicurata": {
        "titolo": "Ubicazione del sinistro non assicurata",
        "verifiche": "L'ubicazione in cui si è verificato il sinistro non corrisponde all'ubicazione del rischio assicurata con la Polizza in oggetto.",
        "riserva": "l'ubicazione in cui si è verificato il sinistro non corrisponde all'ubicazione del rischio assicurata con la Polizza in oggetto",
        "accomp": "L'ubicazione in cui si è verificato il sinistro non risulta quella assicurata con la Polizza in oggetto.",
    },
    "ripristini_prima_sinistro": {
        "titolo": "Ripristini antecedenti alla data del sinistro",
        "verifiche": "Dalla documentazione acquisita i ripristini risultano effettuati in data antecedente alla data del sinistro in oggetto.",
        "riserva": "i ripristini del sinistro risultano avvenuti in data antecedente la data del sinistro in oggetto",
        "accomp": "Dalla documentazione acquisita i ripristini risultano effettuati in data antecedente alla data del sinistro.",
    },
    "inadempimento_obblighi": {
        "titolo": "Inadempimento degli obblighi dell'Assicurato (residui / denuncia tardiva)",
        "verifiche": "L'Assicurato non ha adempiuto agli obblighi a proprio carico previsti in Polizza, il che ha costituito un pregiudizio nell'ambito delle operazioni peritali.",
        "riserva": "l'Assicurato non ha adempiuto agli obblighi contrattuali relativi alla tempistica della denuncia e non ha mantenuto i residui del sinistro",
        "accomp": "L'Assicurato non ha adempiuto agli obblighi a proprio carico previsti in Polizza, con pregiudizio per le operazioni peritali.",
    },
}

# Riserve per concordate/non concordate con importo (selezione_allegati.riserve: [codici]) — testo dopo «in quanto».
RISERVE = {
    "residui_non_mantenuti": "l'Assicurato non ha mantenuto i residui del sinistro",
    "residui_parziali": "l'Assicurato non ha mantenuto parte dei residui del sinistro",
    "tardiva_denuncia": "l'Assicurato non ha adempiuto agli obblighi contrattuali relativi alla tempistica della denuncia del sinistro",
    "tardiva_denuncia_e_residui": "l'Assicurato non ha adempiuto agli obblighi contrattuali relativi alla tempistica della denuncia e non ha mantenuto i residui del sinistro",
    "vincolo_banca": "la Polizza in oggetto è vincolata a favore di una Banca, il cui svincolo è necessario per la liquidazione",
    "ripristini_prima_sinistro": "i ripristini del sinistro risultano avvenuti in data antecedente la data del sinistro in oggetto",
    "preesistenza_non_accertata": "non si è potuto accertare il valore dei beni assicurati",
    "bene_locatario": "il bene oggetto del sinistro rientra nella definizione di FABBRICATO assicurato solo come Rischio Locativo e non è stato possibile accertare che sia una addizione e miglioria apportata dal locatario",
}

# ───────────────────────────── Casi limite per le conclusioni ─────────────────────────────
NOTE_CASI = {
    "atto_non_comunicato": "In considerazione di quanto emerso abbiamo ritenuto opportuno non comunicare alcun esito, né inviare alcun atto di accertamento di danno all'Assicurato.",
    "non_false_aspettative": "In considerazione di quanto emerso, per non creare false aspettative di indennizzo all'Assicurato, abbiamo ritenuto opportuno non comunicare alcun esito, né inviare alcun atto di accertamento di danno all'Assicurato stesso.",
    "senza_delega_pagare": "In considerazione dell'assenza della delega a pagare siamo a relazionarVi in merito.",
    "atto_firmato_tardi": "In data {data} abbiamo comunicato l'esito degli accertamenti peritali all'Assicurato al quale è stato inviato a mezzo email l'atto di liquidazione amichevole di danno da noi predisposto. Tale atto è tornato sottoscritto in data {data_firma}.",
    "agenzia_conferma_rischio": "Avendoci l'Agenzia confermato che il rischio assicurato è rimasto inalterato non abbiamo ritenuto porre alcuna riserva in merito.",
    "esito_agenzia_atto_non_tornato": "In data {data} abbiamo comunicato l'esito peritale all'Agenzia/Broker ed inviato alla/o stessa/o, come richiesto, un atto di liquidazione amichevole da far sottoscrivere all'Assicurato. Ad oggi, nonostante alcuni solleciti, tale atto non è tornato sottoscritto. In considerazione del tempo trascorso abbiamo quindi ritenuto opportuno relazionarVi in merito senza attendere oltre la sottoscrizione dell'atto.",
    "assicurato_non_accetta": "Teniamo ad evidenziare che in data {data} abbiamo provveduto a comunicare l'esito peritale all'Assicurato che, nonostante le spiegazioni fornite, non ha inteso accettare l'importo di liquidazione amichevole proposto. Abbiamo del fatto informato l'Agenzia che, in data {data_agenzia}, ci ha confermato che l'Assicurato non intende accettare l'esito peritale.",
    "modesto_importo_vincolo_banca": "In considerazione del modesto importo del danno ed in considerazione che l'Assicurato risulta aver sostenuto in proprio il pagamento della fattura relativa al ripristino del danno abbiamo ritenuto procedere alla liquidazione non ritenendo pregiudizievole l'assenza dello svincolo da parte della Banca vincolataria.",
    "abitazione_in_condominio": "Teniamo ad evidenziare che l'abitazione dell'Assicurato è ubicata all'interno di un maggior immobile condominiale e l'impianto fisso ({impianto}) oggetto del sinistro potrebbe rientrare in coassicurazione con la Polizza condominiale. L'Assicurato ha comunque dichiarato e sottoscritto in atto di non avere in corso altre coperture assicurative sullo stesso rischio a copertura del danno in oggetto. Anche l'amministratore del Condominio ha sottoscritto la non copertura del danno da parte della Polizza condominiale.",
    "esercizio_in_condominio": "Teniamo ad evidenziare che l'esercizio commerciale dell'Assicurato è ubicato all'interno di un maggior immobile condominiale e l'automazione ({impianto}) oggetto del sinistro potrebbe rientrare in coassicurazione con la Polizza condominiale. L'Assicurato ha comunque dichiarato e sottoscritto in atto di non avere in corso altre coperture assicurative sullo stesso rischio a copertura del danno in oggetto. Anche l'amministratore del Condominio ha sottoscritto la non copertura del danno da parte della Polizza condominiale.",
    "data_sinistro_errata": "Teniamo ad evidenziare che la data del sinistro è riconducibile al {data_corretta} e non come indicato nell'incarico in oggetto al {data_incarico}. Leggendo la denuncia dell'Assicurato riteniamo l'inserimento della data del {data_incarico} un errore di battitura in fase di istruzione pratica da parte dell'Agenzia.",
    "data_sinistro_diversa": "Teniamo ad evidenziare che nell'apertura dell'incarico il sinistro è stato datato {data_incarico} che riteniamo sia unicamente la data in cui lo Studio di amministrazione ha denunciato il sinistro all'Agenzia. Da quanto emerso il sinistro ci risulta riconducibile almeno alla data del {data_corretta}. Quanto emerso non riteniamo abbia arrecato alcun pregiudizio alla definizione del sinistro in oggetto.",
    "assicurato_si_impegna_ripristinare": "L'Assicurato si è impegnato a ripristinare il danno entro i termini contrattuali.",
    "somma_assicurata_al_limite": "La Somma Assicurata derogata ed indicizzata risulta al limite della preesistenza, si consiglia di rivedere tale Somma Assicurata.",
    "danno_in_franchigia": "Teniamo ad evidenziare che il danno in oggetto ci risulta assorbito dalla franchigia contrattuale prevista dalle Condizioni di Polizza.",
    "non_attendiamo_atto": "In considerazione del tempo trascorso abbiamo ritenuto opportuno relazionarVi in merito senza attendere oltre la sottoscrizione dell'atto.",
    "bene_locatario_non_indennizzabile": ("Teniamo ad evidenziare che, da quanto emerso, l'automazione del bene oggetto del sinistro è stata installata dal proprietario dell'immobile e non dall'Assicurato in qualità di locatario. "
                                          "A tal proposito riteniamo rilevare che tale automazione è un bene che rientra nella definizione di Fabbricato che nel caso in oggetto viene assicurato solo come Rischio Locativo. "
                                          "Solo se tale automazione risultasse essere una addizione e miglioria apportata dal locatario al Fabbricato tenuto in locazione potrebbe rientrare nella definizione di Contenuto su cui risulta operativa la Garanzia Fenomeno elettrico."),
    "supplemento_non_diviso": "I ripristini ci risulta siano in fase di ultimazione, per tale motivo ed in considerazione del modesto importo, abbiamo ritenuto opportuno la definizione complessiva senza suddivisione del supplemento d'indennizzo a nuovo (il supplemento d'indennizzo è stato unicamente tenuto separato per scopo di calcolo nel prospetto di stima).",
    "supplemento_non_diviso_breve": "In considerazione che l'Assicurato dovrebbe procedere in un breve periodo al termine dei ripristini ed in considerazione del modesto importo, abbiamo ritenuto opportuno la definizione complessiva senza suddivisione del supplemento d'indennizzo a nuovo (il supplemento d'indennizzo è stato unicamente tenuto separato per scopo di calcolo nel prospetto di stima).",
    "supplemento_non_maturato": "L'Assicurato non ha dato prova di aver provveduto alla riparazione del danno e per tanto non ha maturato il diritto al Supplemento d'Indennizzo come da condizioni contrattuali.",
    "agenzia_atto_tornato": "In data {data} abbiamo comunicato l'esito degli accertamenti peritali all'Agenzia come dalla stessa richiesto. Sempre all'Agenzia abbiamo inviato a mezzo e-mail l'atto di accertamento conservativo del danno da noi predisposto. Tale atto è tornato sottoscritto in data {data_firma}.",
    "agenzia_atto_non_tornato": "L'esito peritale è stato comunicato all'Agenzia in data {data} come dalla stessa richiesto. L'atto di accertamento di danno inviato in Agenzia in data {data_invio} non è, ad oggi, tornato sottoscritto. Siamo quindi a relazionarVi in merito.",
    "ubicazione_precisata": "Teniamo ad evidenziare che l'ubicazione del rischio indicata in Polizza è {ubicazione_polizza} mentre nel corso del sopralluogo abbiamo potuto verificare che la corretta indicazione dell'ubicazione del rischio è {ubicazione_corretta}.",
    "assicurato_agenzia": "Si evidenzia che l'Assicurato è un'Agenzia della Mandante. Per tale motivazione abbiamo ritenuto opportuno concordare il danno lasciando a Voi la liquidazione del sinistro.",
    "garanzia_pra_non_specificata": "Se pur non specificato nel testo dattiloscritto che la Garanzia Fenomeno elettrico sia a Primo Rischio Assoluto abbiamo ritenuto applicare tale forma di assicurazione poiché nelle Condizioni Generali la clausola {clausola} relativa all'estensione per i danni di Fenomeno elettrico riporta la forma a PRA.",
    "pronta_definizione_verbale": "Come da accordo con il liquidatore procediamo alla pronta definizione avendo concordato il danno verbalmente con l'Assicurato.",
    "concordato_verbale": ("In data {data} abbiamo comunicato l'esito degli accertamenti peritali all'Assicurato. L'importo stimato è stato concordato verbalmente con l'Assicurato, il quale ha fornito i dati IBAN per il bonifico. "
                           "Pertanto abbiamo provveduto ad inoltrare l'atto di liquidazione amichevole da noi predisposto. In considerazione dell'accordo verbale siamo a relazionarVi in merito predisponendo la liquidazione del danno. "
                           "Sarà nostra cura restituirVi l'atto sottoscritto qualora pervenisse presso i nostri uffici."),
    "costi_extra_caldaia": "Evidenziamo che gli interventi edili ed idraulici per la canna fumaria e gli allacci alla rete idrica non sono coperti da nessuna delle garanzie prestate dalla Polizza.",
    "miglioria_applicata": "È stata applicata una miglioria del {percentuale}%.",
    "preesistenza_deduttiva": "In assenza di elementi di criticità si è provveduto ad una stima deduttiva del valore di preesistenza che abbiamo ritenuto congrua.",
    "preesistenza_non_verificabile": "Il valore di preesistenza non è verificabile poiché non si è potuto accertare il valore dei beni assicurati.",
    "deroga_1907_5000": "Si conviene che per sinistri il cui indennizzo complessivo non sia superiore a € 5.000,00 non si terrà conto di quanto indicato nell'articolo 1907 del Codice Civile.",
    "deroga_1907_7500": "Si conviene che per sinistri il cui indennizzo complessivo non sia superiore a € 7.500,00 non si terrà conto di quanto indicato nell'articolo 1907 del Codice Civile.",
    "scoperto_limitatori_cei": ("Scoperto del 20% col minimo del doppio della franchigia prevista in considerazione di quanto previsto dall'articolo {articolo} - Operatività della Garanzia: relativamente alle apparecchiature elettroniche e alle schede e ai sistemi "
                                "elettronici al servizio di singoli macchinari o inglobati in essi è condizione essenziale per l'operatività della Garanzia che tali beni siano protetti con limitatori di sovratensioni a norma CEI."),
    "cliente_virtuoso": "Sinistro su polizza di cliente virtuoso: definito con pronta definizione applicando il «bonus franchigia» previsto dal contratto.",
}

# ───────────────────────────── Rivalsa ─────────────────────────────
RIVALSA = {
    "si_presupposti": "SI - Sussistono a nostro avviso i presupposti per una rivalsa nei confronti del Fornitore/Distributore dell'energia elettrica.",
    "si_sovratensione_esterna_tecnico": ("SI - In considerazione degli elementi che è stato possibile acquisire (tipologia del danno, assenza di fulminazione a terra il giorno del sinistro e relazione tecnica del tecnico intervenuto per conto dell'Assicurato) "
                                         "riteniamo che il danno potrebbe essere riconducibile ad una sovratensione di origine esterna. Non possiamo escludere una possibile responsabilità del Fornitore/Distributore dell'energia elettrica. "
                                         "A tal proposito segnaliamo che l'Assicurato non ci risulta, ad oggi, aver fatto alcuna richiesta danni a tale Fornitore/Distributore di energia elettrica. Siamo consapevoli comunque che tali Enti mostrano raramente disponibilità ad accogliere tali richieste."),
    "si_sovratensione_esterna_denuncia": ("SI - In considerazione degli elementi che è stato possibile acquisire (denuncia dell'Assicurato, tipologia del danno ed assenza di fulminazione a terra il giorno del sinistro) riteniamo che il danno potrebbe essere riconducibile ad una sovratensione di origine esterna "
                                          "proveniente dalla linea di alimentazione del Fornitore/Distributore dell'energia elettrica nei confronti del quale potrebbe essere fatta un'azione di rivalsa. A tal proposito l'Assicurato non ci risulta, ad oggi, aver fatto alcuna richiesta danni a tale Fornitore/Distributore di energia elettrica. "
                                          "Siamo consapevoli comunque che tali Enti mostrano raramente disponibilità ad accogliere tali richieste."),
    "si_solo_denuncia": ("SI - In considerazione di quanto riportato in denuncia da parte dell'Assicurato lo stesso riconduce il sinistro ad uno sbalzo di tensione proveniente dalla linea di alimentazione del Fornitore/Distributore dell'energia elettrica nei confronti del quale potrebbe essere fatta un'azione di rivalsa. "
                         "A tal proposito l'Assicurato non ci risulta, ad oggi, aver fatto alcuna richiesta danni a tale Fornitore/Distributore di energia elettrica e comunque non ci ha fornito alcun elemento utile a comprovare quanto asserito in denuncia."),
    "no_nessun_elemento": "NO - Non sussistono a nostro avviso elementi che consentano di individuare precise responsabilità di terzi nel sinistro occorso e, conseguentemente, che permettano di avviare con successo un'azione di rivalsa.",
    "no_fulminazione_tecnico": ("NO - In considerazione degli elementi che è stato possibile acquisire (denuncia dell'Assicurato, tipologia del danno, presenza di fulminazione a terra il giorno del sinistro e relazione del tecnico intervenuto per conto dell'Assicurato) "
                                "riteniamo che il danno potrebbe essere riconducibile ad una sovratensione di origine esterna da fulminazione a terra, riteniamo pertanto non ravvisabile una responsabilità del Fornitore/Distributore dell'energia elettrica. "
                                "A tal proposito segnaliamo che l'Assicurato, nell'incertezza sulla causalità dell'evento, non ci risulta, ad oggi, aver fatto alcuna richiesta danni a tale Fornitore/Distributore di energia elettrica."),
    "no_fulminazione": "NO - In considerazione degli elementi che è stato possibile acquisire (denuncia dell'Assicurato, tipologia del danno e presenza di fulminazione a terra il giorno del sinistro), riteniamo non sussistere alcuna responsabilità di terzi e quindi nessun elemento per eventuali azioni di rivalsa.",
}

# ───────────────────────────── Origine del danno e tipo di sopralluogo (casi positivi) ─────────────────────────────
ORIGINE_DANNO = {
    "interna": "con ogni probabilità a seguito di una variazione di tensione all'interno della rete elettrica dell'impianto dell'Assicurato",
    "esterna": "con ogni probabilità a seguito di una variazione di tensione proveniente dalla rete elettrica esterna rispetto all'impianto dell'Assicurato",
    "fulmine": "",   # nessuna causa tra parentesi: si aggiunge la frase della fulminazione
}
FRASE_FULMINAZIONE = "Evidenziamo la presenza di episodi di fulminazione il giorno del sinistro nelle immediate vicinanze dell'ubicazione del rischio."

# tipo di sopralluogo: frase di apertura (il motore aggiunge «prendendo visione …» dove serve)
SOPRALLUOGO_TIPI = {
    "ubicazione": "A seguito dell'incarico ricevuto è stato effettuato sopralluogo presso l'ubicazione del rischio previa disponibilità da parte dell'Assicurato.",
    "tecnico_riparatore": ("A seguito dell'incarico ricevuto abbiamo provveduto a prendere contatto con l'Assicurato il quale ci ha indicato che i residui del sinistro erano visionabili presso il tecnico intervenuto per Suo conto. "
                           "Abbiamo quindi effettuato il sopralluogo presso il tecnico intervenuto per conto dell'Assicurato dove abbiamo potuto visionare i residui del sinistro."),
    "amministratore": ("A seguito dell'incarico ricevuto abbiamo provveduto a prendere contatto con l'Assicurato ed in particolare con lo Studio di amministrazione del Condominio assicurato che ci ha indicato che i residui del sinistro erano visionabili presso lo Studio di amministrazione. "
                       "Abbiamo quindi effettuato un primo sopralluogo presso lo Studio di amministrazione del Condominio dove abbiamo potuto visionare i residui del sinistro."),
    "documentale": ("A seguito dell'incarico ricevuto abbiamo contattato l'Assicurato al fine di acquisire le informazioni necessarie allo svolgimento dell'attività peritale. Sulla base di quanto emerso in fase di primo contatto con l'Assicurato, "
                    "ricorrendo le condizioni previste, abbiamo ritenuto opportuno espletare l'incarico in Authority mediante Perizia Documentale. È stata acquisita la documentazione fotografica dei beni lamentati danneggiati ed i giustificativi di ripristino del danno."),
}
# versioni brevi per rientrare nei 1000 caratteri della nota ReClaim
SOPRALLUOGO_BREVI = {
    "tecnico_riparatore": "È stato effettuato sopralluogo presso il tecnico intervenuto per conto dell'Assicurato, dove abbiamo visionato i residui del sinistro.",
    "amministratore": "È stato effettuato sopralluogo presso lo Studio di amministrazione del Condominio, dove abbiamo visionato i residui del sinistro.",
    "documentale": "L'incarico è stato espletato in Authority mediante perizia documentale, acquisendo documentazione fotografica e giustificativi di ripristino.",
}
SENZA_RESIDUI_POSITIVO = ("Al sopralluogo abbiamo preso visione {bene} già ripristinat{des} ma non ci è stato mostrato alcun residuo di tale ripristino. "
                          "Evidenziamo che la mancanza dei residui del sinistro non ci permette di dare indicazioni circa l'origine e la natura del lamentato danno e non ci permette quindi di esprimerci in merito allo stesso. "
                          "La stima del danno è stata redatta per puro scopo di calcolo prendendo altresì in considerazione i prezzi medi di mercato per ripristini similari per prestazioni e funzionalità.")

# ───────────────────────────── Non concordate: motivi aggiuntivi ─────────────────────────────
# (si innestano in MOTIVI_NON_CONCORDATO di stima.py)
MOTIVI_NON_CONCORDATO_EXTRA = {
    "agenzia_atto_non_tornato": "L'esito peritale è stato comunicato all'Agenzia come dalla stessa richiesto e l'atto di accertamento del danno inviato in Agenzia ad oggi non è tornato sottoscritto: siamo a relazionarVi in merito senza attendere oltre.",
    "concordato_verbale": NOTE_CASI["concordato_verbale"].replace("In data {data} abbiamo", "Abbiamo"),
    "senza_delega_pagare": NOTE_CASI["senza_delega_pagare"],
    "atto_sotto_franchigia": "Abbiamo comunicato l'esito peritale all'Agenzia di portafoglio al fine di poter informare direttamente il proprio Assicurato, inviando alla stessa un atto di accertamento del danno per un importo di € 0,00 che, con ogni probabilità, non tornerà sottoscritto: siamo a relazionarVi in merito senza attendere oltre.",
}

# ───────────────────────────── Comunicazioni (mail / WhatsApp / interlocutorie) ─────────────────────────────
# Segnaposto {chiave}; `frasi.py mostra CODICE chiave=valore`. Rispettano le regole del progetto: dare del tu al perito (qui si scrive
# agli esterni, quindi Lei), numero sinistro in testo semplice per gli esterni, niente firma (la mette Gmail).
BULLET_ATTO = {
    "iva_esclusa": "L'importo è IVA esclusa;",
    "iva_integrabile": "La liquidazione è da intendersi IVA esclusa e si potrà richiedere l'integrazione dell'IVA, entro i termini di polizza, presentando regolare fattura.",
    "deprezzamento": "La Polizza prevede la liquidazione con l'applicazione di un deprezzamento in funzione dell'età del bene danneggiato;",
    "deprezzamento_proporzionale": "La polizza prevede il pagamento a stato d'uso del bene ed è stato, quindi, applicato un deprezzamento proporzionale all'età del bene ({bene}, come dichiarata dall'Assicurato) e allo stato di manutenzione del bene;",
    "franchigia": "La Polizza prevede una franchigia di € {franchigia} per la garanzia Fenomeno Elettrico;",
    "supplemento_applicato": "Non essendo stata fornita prova di avvenuta riparazione è stato applicato il supplemento di indennizzo che potrà essere riscattato dimostrando, tramite presentazione della fattura di riparazione e/o foto dell'impianto nuovo, l'avvenuto intervento di riparazione/sostituzione.",
    "miglioria": "È stata applicata una miglioria del {percentuale}%;",
    "nessuna_documentazione": "Non è stata presentata nessuna documentazione di richiesta (preventivi/fatture) per i beni danneggiati quindi si è proceduto con la stima redatta dal perito; qualora si voglia richiedere riesame della stima sarà necessario rispondere alla presente email allegando i giustificativi da esaminare;",
    "nessuna_foto": "Non è stata presentata nessuna documentazione fotografica inerente il bene «{bene}» e non è stato possibile riportarlo a stima;",
    "intervento_valutato": "L'intervento di ripristino della {bene} è stato valutato in € {importo} ritenendo che altri eventuali costi siano da attribuirsi ad interventi di sostituzione o miglioria delle tubature a servizio dell'impianto e tali interventi non risultano coperti da nessuna delle garanzie prestate dalla Polizza;",
    "importo_differisce": "L'importo differisce da quello preventivato in quanto risultano opere non coperte da nessuna delle garanzie prestate dalla Polizza, in particolare: {opere};",
}

COMUNICAZIONI = {
    # — invio atto —
    "invio_atto_mail": ("Gentile Assicurato,\ncon la presente siamo ad inviare l'atto di definizione del sinistro in oggetto.\n\nEvidenziamo che:\n{elenco_bullet}\n\n"
                        "Può accelerare il processo di liquidazione rispondendo a questa mail «accetto l'importo» e fornendo contestualmente l'IBAN su cui accreditare l'importo, procedendo successivamente con la firma dell'atto, anche presso la Sua agenzia di riferimento che ci legge in copia."),
    "invio_atto_whatsapp": ("Buongiorno, sono il perito incaricato per il sinistro del {data_sinistro}. Le allego l'atto da restituire «compilato» e firmato, verrà inviata una copia anche alla Sua Agenzia, se preferisce può andare a firmarlo in sede da loro. Grazie"),
    "accelerare_liquidazione_whatsapp": ("Può accelerare il processo di liquidazione rispondendo a questo messaggio «accetto l'importo» e fornendo contestualmente l'IBAN su cui accreditare l'importo, procedendo successivamente con la firma dell'atto, anche presso la Sua agenzia di riferimento."),
    "esito_con_stima_whatsapp": ("Buongiorno, sono il perito incaricato del sinistro per {assicurato}. Sulla base delle risultanze al momento disponibili, la nostra quantificazione del danno ammonta ad € {danno} che, al netto delle delimitazioni di Polizza "
                                 "(nello specifico franchigia di € {franchigia} / scoperto del {scoperto}% relativamente alla Garanzia Fenomeni elettrici), determina un indennizzo pari ad € {indennizzo} IVA esclusa."),
    "attesa_iban_concordato_verbale": "Restiamo in attesa dell'IBAN per poter procedere con la liquidazione con concordato verbale.",
    # — richieste (neutre, nessun criterio peritale) —
    "richiesta_foto_whatsapp": ("Buongiorno, sono il perito incaricato del sinistro per {assicurato}, al fine di avanzare la pratica Le chiedo di mandarmi delle foto del bene danneggiato e delle componenti danneggiate (se accessibili in sicurezza) e dell'esterno dell'abitazione. "
                                "Le evidenzio che non sarà possibile in nessun caso procedere con l'indennizzo in assenza delle suddette foto. Abbiamo anche necessità di avere copia dettagliata dei giustificativi per il ripristino del lamentato danno."),
    "videoperizia_whatsapp": ("Buongiorno, sono il perito incaricato per il sinistro al {bene}. Per poter procedere con la perizia vorrei fissare una videochiamata con lei dove mi può mostrare i residui. Possiamo farla nei prossimi giorni, nell'orario che le viene più comodo tra le 10:00 e le 19:00. "
                          "Le servirà uno smartphone con connessione cellulare (sconsigliamo di usare la rete WiFi). Di solito dura meno di 15 minuti."),
    # — restituite —
    "restituita_mail": ("Buongiorno,\n\nil sinistro è stato restituito in data {data} su espressa indicazione della Compagnia.\n\nPertanto non sono più incaricato della gestione e non ho più accesso alla relativa documentazione, né posso esprimermi in merito.\n\n"
                        "Per qualsiasi necessità sarà necessario interfacciarsi direttamente con il liquidatore incaricato.\n\nCordiali saluti,"),
    # — esito a zero —
    "esito_zero_franchigia": ("Buongiorno, sono il perito incaricato per il sinistro del {data_sinistro}. Sulla base delle risultanze al momento disponibili, la nostra quantificazione del danno ammonta ad € 0,00 che, al netto delle delimitazioni di Polizza "
                              "(nello specifico franchigia di € {franchigia} / scoperto dello {scoperto}% relativamente alla Garanzia Fenomeni elettrici), determina un indennizzo pari ad € 0,00 IVA esclusa."),
}

# Interlocutorie (aggiornamenti intermedi verso la Mandante / note di stato): codice → testo
INTERLOCUTORIE = {
    "attesa_giustificativi_chiarimenti": "Ad oggi, siamo in attesa di ricevere i giustificativi dall'Assicurato per un chiarimento circa gli interventi effettuati.",
    "attesa_documentazione_dopo_sopralluogo": "Siamo ad informare che è stato possibile effettuare il sopralluogo in data {data}; ad oggi siamo in attesa di ricevere la documentazione richiesta all'Assicurato ({documenti}).",
    "attesa_tecnico_riparatore": "Siamo in attesa di avere alcune delucidazioni dal tecnico riparatore intervenuto per conto dell'Assicurato.",
    "attesa_accettazione_esito": "Abbiamo comunicato l'esito della stima del danno all'Assicurato. Ad oggi, siamo in attesa di avere notizie circa l'accettazione o meno dell'esito peritale proposto.",
    "attesa_agenzia_rischio": "Siamo in attesa di ricevere delucidazioni sul rischio assicurato dall'Agenzia di competenza.",
    "attesa_documentazione_assicurato": "Siamo in attesa di ricevere documentazione dall'Assicurato per poter terminare le opportune verifiche peritali.",
    "secondo_sopralluogo": "In considerazione di un'integrazione di denuncia pervenuta successivamente al ns. sopralluogo, siamo in attesa di concordare un secondo sopralluogo con l'Assicurato.",
    "attesa_atto_firmato": "Inviato atto in data {data}, siamo in attesa della restituzione dell'atto firmato.",
    "esito_entro_data": "Sopralluogo effettuato in data {data}, stiamo ultimando gli accertamenti peritali. Entro il {data_esito} provvederemo a comunicare esito.",
}


# ───────────────────────────── Funzioni usate dal motore ─────────────────────────────
class _Vuoti(dict):
    def __missing__(self, k): return "{" + k + "}"


def riempi(testo: str, **kw) -> str:
    return testo.format_map(_Vuoti(**kw))


def minuscola(t: str) -> str:
    t = (t or "").strip().rstrip(".")
    return t[:1].lower() + t[1:] if t else ""


def verifica_negativa(codice: str, sopralluogo: bool) -> str:
    """Testo tecnico della negativa (1.3 / nota ReClaim), dopo l'apertura del sopralluogo."""
    c = NEGATIVE[codice]
    return (c["verifiche"] if (sopralluogo or "documentale" not in c) else c["documentale"])


def elenca(sezione: str = "") -> dict:
    tutti = {"negative": {k: v["titolo"] for k, v in NEGATIVE.items()}, "riserve": dict(RISERVE),
             "note": {k: v for k, v in NOTE_CASI.items()}, "rivalsa": dict(RIVALSA),
             "origine": dict(ORIGINE_DANNO), "sopralluogo": dict(SOPRALLUOGO_TIPI),
             "comunicazioni": dict(COMUNICAZIONI), "interlocutorie": dict(INTERLOCUTORIE), "bullet_atto": dict(BULLET_ATTO)}
    return tutti.get(sezione) or tutti
