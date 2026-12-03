"""Controllo del testo della relazione SF prima di allegarla (porta il controllo del cruscotto di Sinistri Chiari).

Funzione pura: riceve il testo estratto dal PDF (layout mantenuto) e restituisce l'elenco dei problemi.
L'estrazione del testo resta fuori (client o servizio); i dati di contesto (negativa, collegati, beni comuni)
arrivano come parametri.
"""
from __future__ import annotations

import re

NON_SOPRALLUOGO = "non è stato possibile effettuare il sopralluogo"


def _normalizza(testo: str) -> str:
    return re.sub(r"[ \t]+", " ", testo or "")


def _vuoto(t: str, etichetta: str) -> bool:
    m = re.search(etichetta + r"[ \t]*(.*)", t)
    return (not m) or not m.group(1).strip() or re.match(r"GG |Data |La pratica", m.group(1).strip()) is not None


def controlla_relazione(
    testo: str, *, negativa: bool = False, collegati: bool = False, beni_comuni: bool = False
) -> list[str]:
    """Elenco dei problemi della relazione (vuoto = ok). Messaggi pensati per il perito."""
    t = _normalizza(testo)
    piatto = re.sub(r"\s+", " ", t)
    err: list[str] = []
    if _vuoto(t, r"Data Sopralluogo:") and NON_SOPRALLUOGO not in t:
        err.append("Data Sopralluogo vuota")
    if re.search(r"Pagamento a favore di:\s*\n\s*C\.F", t):
        err.append("Pagamento a favore di vuoto")
    if re.search(r"C\.F\. / P\.Iva\s*\n\s*c/o", t):
        err.append("C.F./P.Iva vuoto")
    if re.search(r"Perito:\s*\n", t) or "{!" in t:
        err.append("Perito vuoto o segnaposto (campo Perito della scheda SF non valorizzato): verificare prima di allegare")
    if re.search(r"Osservazioni.*in quanto\s*\n", t):
        err.append("Frase della riserva senza motivo ('in quanto' vuoto)")
    if "Somma Assicurata" in t and re.search(r"€ 0,00\s+(NO|SI)\s*\n", t) and not negativa:
        err.append("Somma assicurata a 0")
    if negativa:
        if "Si eleva formale motivata riserva" not in t:
            err.append("Manca la frase 'Si eleva formale motivata riserva'")
        if "è stato effettuato sopralluogo" not in t and NON_SOPRALLUOGO not in t and "In sede di sopralluogo" not in t:
            err.append("1.3 senza la descrizione di quanto verificato al sopralluogo")
    if collegati and "perizia separata (sinistri collegati)" not in piatto:
        err.append("Sinistro collegato: manca nel 1.3 il riferimento alle altre polizze/sinistri")
    if beni_comuni and "ripartito in quote" not in piatto:
        err.append("Beni comuni: manca nel 1.3 la ripartizione in quote")
    if "STIMA CONSERVATIVA" in t and not re.search(r"Danno liquidabile:\s*€\s*0,00", t):
        err.append("Stima conservativa ma danno liquidabile diverso da 0 in 1.6")
    if "Parere sul mantenimento" in t and re.search(r"Non favorevole", t):
        err.append("Parere sul mantenimento «Non favorevole»: va sempre Favorevole (altrimenti si consiglia alla compagnia di recedere)")
    if "Atto di liquidazione sottoscritto" not in t or "Importo concordato" not in t:
        err.append("Sezione pagamento incompleta")
    if not re.search(r"Fenomeno elettrico[\s\S]{0,200}?€\s*[\d.]+,\d\d", t):
        err.append("2.1 Verifiche contrattuali: garanzia FE senza forma/limite compilati")
    if not re.search(r"Partite Assicurate[\s\S]{0,300}?Valore (Nuovo|Intero)", t):
        err.append("2.1 Partita senza criterio di valutazione (tendina non compilata)")
    for etichetta in (
        "Verbale di sopralluogo firmato",
        "Atto di liquidazione sottoscritto",
        "Importo concordato",
        "Modalità di pagamento",
    ):
        m = re.search(etichetta + r"[ \t]*([^\n]*)", t)
        if not m or not m.group(1).strip():
            err.append(f"Sezione pagamento: «{etichetta}» vuota (tendina non selezionata)")
    if not re.search(r"Parere sul mantenimento[\s\S]{0,80}?(Favorevole|Non favorevole)", t):
        err.append("Parere sul mantenimento della polizza non selezionato")
    return err
