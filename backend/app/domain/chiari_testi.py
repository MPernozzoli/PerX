"""Regole di testo della stima Chiari che usano il catalogo frasi (`chiari_frasi`).

Funzioni pure sui dizionari della stima: testo delle negative, indennizzo nullo, frasi di esclusione,
beni comuni, conclusioni dei casi limite, importo già proposto. Porta ciò che mancava rispetto al cruscotto.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.domain import chiari_frasi as frasi

NOTE_RECLAIM_MAX = 1000
_VOCALI = "aeiouàèéìòùhAEIOUÀÈÉÌÒÙH"

FRASI_ESCLUSIONE = {
    "non_indennizzabile": "in quanto non indennizzabili a termini di polizza",
    "danno_indiretto": "in quanto conseguenza del guasto di altri componenti e non effetto diretto dell'evento, costituendo un danno indiretto non indennizzabile a termini di polizza",
    "bene_non_visionato": "in quanto riferite a beni non visionati, per i quali non è stato possibile accertare il danno",
    "non_pertinente": "in quanto non riconducibili all'evento denunciato",
    "non_documentato": "in quanto non è stato possibile accertarne il danno",
    "fuori_garanzia": "in quanto non rientranti nella garanzia prestata dalla polizza",
    "duplicato": "in quanto già comprese in altre voci",
    "opere_accessorie": "in quanto interventi edili ed idraulici non coperti da nessuna delle garanzie prestate dalla Polizza",
    "altro": "in quanto non indennizzabili a termini di polizza",
}

FRASE_NON_ACCERTATO = (
    "in sede di sopralluogo non è stato possibile verificare né accertare il danno denunciato, in quanto ad oggi "
    "non è stato eseguito alcun intervento di riparazione, né è stata fornita documentazione a supporto."
)

STATI_DOPO_ATTO = {"ATTO_INVIATO", "STIMA_DA_RIVEDERE", "DA_CHIUDERE", "CHIUSURA_DA_RIVEDERE", "CHIUSO"}


def _testo(value: Any) -> str:
    return str(value or "").strip()


def euro_it(value: Decimal | float | str) -> str:
    return f"{Decimal(str(value)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def articolato(nome: str, genere: str = "m") -> str:
    n = nome.strip()
    if n[:1] in _VOCALI:
        return "dell'" + n
    if genere == "f":
        return "della " + n
    low = n.lower()
    if low[:1] in "zxy" or low[:2] in ("gn", "ps", "pn") or (low[:1] == "s" and low[1:2] and low[1:2] not in _VOCALI):
        return "dello " + n
    return "del " + n


def elenco_beni(nomi: list[str]) -> str:
    if not nomi:
        return "il bene denunciato"
    if len(nomi) == 1:
        return nomi[0]
    return ", ".join(nomi[:-1]) + " e " + nomi[-1]


def visione_beni(beni: list[dict]) -> tuple[str, str]:
    """Oggetto di «preso visione» e desinenza del participio."""
    if len(beni) == 1:
        g = beni[0].get("genere", "m")
        return articolato(beni[0]["nome"], g), ("a" if g == "f" else "o")
    if not beni:
        return "del bene denunciato", "o"
    return "dei seguenti beni: " + elenco_beni([b["nome"] for b in beni]), "i"


def testo_negativa(beni: list[dict], sopralluogo: bool, caso: str | None = None) -> str:
    visione, des = visione_beni(beni)
    apertura = (
        "A seguito dell'incarico ricevuto è stato effettuato sopralluogo presso l'ubicazione del rischio "
        f"previa disponibilità da parte dell'Assicurato, prendendo visione {visione}, lamentat{des} come danneggiat{des} "
        "a seguito del sinistro in oggetto. "
        if sopralluogo
        else "A seguito dell'incarico ricevuto non è stato possibile effettuare il sopralluogo presso l'ubicazione del rischio. "
    )
    if not caso:
        return apertura + "Sulla base degli accertamenti svolti e della documentazione esaminata, il danno lamentato non risulta indennizzabile a termini di polizza."
    c = frasi.NEGATIVE[caso]
    verifiche = frasi.verifica_negativa(caso, sopralluogo)
    con = "A seguito dell'incarico ricevuto è stato effettuato sopralluogo presso l'ubicazione del rischio previa disponibilità da parte dell'Assicurato. "
    senza = "A seguito dell'incarico ricevuto non è stato possibile effettuare il sopralluogo presso l'ubicazione del rischio. "
    if c.get("apertura_propria") and sopralluogo:
        apertura = con
        verifiche = verifiche.replace("del bene oggetto del sinistro già ripristinato", f"{visione} già ripristinat{des}", 1)
    elif c.get("senza_sopralluogo"):
        apertura = con if sopralluogo else senza
    if c.get("senza_beni"):
        apertura = con if sopralluogo else senza
    chiusa = (
        " Non risulta pertanto alcun danno indennizzabile a termini di polizza."
        if c.get("senza_beni")
        else " Il danno lamentato non risulta pertanto indennizzabile a termini di polizza."
    )
    testo = apertura + verifiche + chiusa
    if len(testo) > NOTE_RECLAIM_MAX:
        testo = testo.replace(visione, "dei beni", 1)
    if len(testo) > NOTE_RECLAIM_MAX:
        testo = apertura.split(", prendendo visione")[0].rstrip(".") + ". Il danno lamentato non risulta indennizzabile in quanto " + c["riserva"] + "."
    return testo


def avvisi_frasi(selezione: dict, testo_reclaim: str) -> list[str]:
    out: list[str] = []
    caso = selezione.get("motivo_negativa")
    if caso and frasi.NEGATIVE[caso].get("senza_sopralluogo") and selezione.get("sopralluogo_effettuato") and caso != "no_residui":
        out.append(f"Negativa «{caso}»: di norma senza sopralluogo; se non c'è stato metti sopralluogo_effettuato=false.")
    if caso == "no_residui" and not selezione.get("sopralluogo_effettuato"):
        out.append("Negativa «no_residui» senza sopralluogo: il caso presuppone che il bene sia stato visto già ripristinato; per l'istruttoria documentale si usa la variante documentale.")
    if selezione.get("sopralluogo_tipo") == "documentale" and selezione.get("sopralluogo_effettuato"):
        out.append("Perizia documentale: di norma sopralluogo_effettuato=false (niente foto obbligatorie, nessuna data sopralluogo).")
    if len(testo_reclaim) > NOTE_RECLAIM_MAX:
        out.append(f"Nota ReClaim di {len(testo_reclaim)} caratteri (max {NOTE_RECLAIM_MAX}): ridurre.")
    for cod in selezione.get("note_casi") or []:
        mancanti = sorted(set(re.findall(r"\{(\w+)\}", frasi.NOTE_CASI[cod])) - set(selezione.get("note_casi_dati") or {}))
        if mancanti:
            out.append(f"note_casi «{cod}»: mancano in note_casi_dati i valori {', '.join(mancanti)}.")
    return out


def conclusioni_extra(selezione: dict) -> str:
    """Frasi dei casi limite e della rivalsa per le conclusioni della relazione SF."""
    dati = selezione.get("note_casi_dati") or {}
    parti: list[str] = []
    caso = selezione.get("motivo_negativa")
    if caso and frasi.NEGATIVE[caso].get("conclusioni"):
        parti.append(frasi.NEGATIVE[caso]["conclusioni"])
    parti.extend(frasi.riempi(frasi.NOTE_CASI[x], **dati) for x in selezione.get("note_casi") or [])
    if selezione.get("rivalsa"):
        parti.append("Possibilità di rivalsa: " + frasi.RIVALSA[selezione["rivalsa"]])
    return " ".join(parti)


def frasi_escluse(beni: list[dict]) -> list[str]:
    gruppi: dict[str, list[str]] = {}
    for b in beni:
        for v in b.get("componenti", []):
            if v.get("ammessa"):
                continue
            nome = _testo(v.get("descrizione"))
            nome = nome[:1].lower() + nome[1:]
            motivo = v.get("motivo_esclusione") or "non_indennizzabile"
            if nome and nome not in gruppi.setdefault(motivo, []):
                gruppi[motivo].append(nome)
    out: list[str] = []
    for motivo, nomi in gruppi.items():
        if not nomi:
            continue
        if len(nomi) == 1:
            elenco = nomi[0]
        elif any("," in n for n in nomi):
            elenco = "; ".join(nomi)
        else:
            elenco = ", ".join(nomi[:-1]) + " e " + nomi[-1]
        out.append(f"Non sono state riconosciute le voci relative a {elenco}, {FRASI_ESCLUSIONE.get(motivo, FRASI_ESCLUSIONE['altro'])}.")
    return out or ["Le voci escluse non sono state riconosciute in quanto non indennizzabili a termini di polizza."]


def frase_non_accertato(selezione: dict) -> str:
    return _testo(selezione.get("motivo_non_accertato")) or FRASE_NON_ACCERTATO


def testo_nullo(beni: list[dict], selezione: dict) -> str:
    """1.3 e nota ReClaim dell'indennizzo nullo con riserva."""
    denuncia = selezione.get("denuncia_testo") or f"È stato denunciato un danno a carico {visione_beni(beni)[0]} a seguito di fenomeno elettrico."
    if not denuncia.endswith("."):
        denuncia += "."
    frase = frase_non_accertato(selezione)
    return (
        f"{denuncia} {frase[:1].upper() + frase[1:]} Procediamo pertanto "
        "con la restituzione della perizia a indennizzo nullo, restando eventualmente a disposizione per un seguito qualora i "
        "componenti danneggiati vengano messi a disposizione per gli accertamenti peritali."
    )


def accompagnatoria_negativa(stima: dict, nullo: bool = False, selezione: dict | None = None) -> str:
    """Testo dell'atto conservativo delle negative."""
    if not stima.get("testi_v3"):
        return ""
    sel = selezione or {}
    mna = _testo(sel.get("motivo_non_accertato"))
    caso = sel.get("motivo_negativa")
    if _testo(stima.get("accompagnatoria_extra")):
        extra = _testo(stima["accompagnatoria_extra"])
    elif caso:
        extra = frasi.NEGATIVE[caso]["accomp"]
    elif nullo and mna:
        extra = (
            mna[:1].upper() + mna[1:] + " Restiamo a disposizione per un seguito qualora i componenti danneggiati "
            "vengano messi a disposizione per gli accertamenti peritali."
        )
    elif nullo:
        extra = (
            "In sede di sopralluogo non è stato possibile verificare né accertare il danno denunciato, in quanto ad oggi non è stato "
            "eseguito alcun intervento di riparazione, né è stata fornita documentazione a supporto. Restiamo a disposizione per un "
            "seguito qualora i componenti danneggiati vengano messi a disposizione per gli accertamenti peritali."
        )
    else:
        extra = "Il danno lamentato non risulta indennizzabile a termini di polizza."
    return f"ATTO CONSERVATIVO. {extra}"


def frasi_comuni(beni: list[dict]) -> list[str]:
    """Beni comuni (sinistri collegati): danno complessivo e quota imputata a questa polizza."""
    out: list[str] = []
    for b in beni:
        c = b.get("comune")
        if not c:
            continue
        servizio = (
            f"a servizio comune di {c['unita_servite']} unità del fabbricato" if c.get("unita_servite") else "a servizio comune del fabbricato"
        )
        quota = f"{Decimal(str(c['quota_percentuale'])):.2f}".replace(".", ",").rstrip("0").rstrip(",")
        out.append(
            f"Il danno {articolato(b['nome'], b.get('genere') or 'm')}, {servizio}, è stato stimato complessivamente in "
            f"€ {euro_it(c['totale_intero'])}; alla presente polizza è stata imputata la quota del {quota}%, "
            f"pari a € {euro_it(b['totale_ammesso'])}."
        )
    return out


def importo_gia_proposto(record: dict) -> Decimal | None:
    """Massimo liquidabile già proposto in un atto inviato (`atti_inviati[].importo`, altrimenti `importo_atto`)."""
    importi: list[Decimal] = []
    for a in record.get("atti_inviati") or []:
        try:
            if a.get("importo") not in (None, ""):
                importi.append(Decimal(str(a["importo"])))
        except (InvalidOperation, ValueError):
            pass
    inviato = bool(record.get("atti_inviati")) or record.get("stato") in STATI_DOPO_ATTO
    if not importi and inviato and record.get("importo_atto") not in (None, ""):
        try:
            importi.append(Decimal(str(record["importo_atto"])))
        except (InvalidOperation, ValueError):
            pass
    return max(importi) if importi else None


def avviso_importo_inferiore(record: dict | None, liquidabile: Decimal | float | str) -> str | None:
    """Dopo un atto inviato non si offre meno, salvo eccezione approvata espressamente dal perito."""
    if not record:
        return None
    gia = importo_gia_proposto(record)
    if gia is None:
        return None
    nuovo = Decimal(str(liquidabile))
    if nuovo >= gia:
        return None
    return (
        f"AVVISO IMPORTO INFERIORE: liquidabile {nuovo:.2f} € sotto l'importo già proposto in atto {gia:.2f} € "
        "(dopo un atto inviato non si offre meno, salvo eccezione approvata espressamente dal perito)."
    )


def avvisi_relazione(c: dict) -> list[str]:
    """Controlli della segreteria sulla relazione SF, sui dati della stima (non sul PDF)."""
    per = c.get("perizia") or {}
    out: list[str] = []
    if not (per.get("pagamento") or {}).get("beneficiario"):
        out.append("Relazione SF: manca 'Pagamento a favore di' (beneficiario = assicurato da SF, anche per negative e non concordate).")
    if per.get("somma_assicurata") is None:
        out.append("Relazione SF: manca la somma assicurata della partita: cercarla in polizza/documenti, altrimenti chiederla all'agenzia (domanda neutrale).")
    garanzie = c.get("garanzie") or (c.get("input") or {}).get("garanzie", [])
    gar = {round(float(g.get("massimale") or 0), 2) for g in garanzie if isinstance(g, dict)}
    if per.get("somma_assicurata") is not None and round(float(per["somma_assicurata"]), 2) in gar - {0.0}:
        out.append("Relazione SF: la somma assicurata coincide con il massimale/limite FE: serve la somma della PARTITA; se coincide davvero, conferma.")
    sel = c.get("selezione_allegati") or {}
    if sel.get("esito") == "NON_CONCORDATO" and not sel.get("motivo_non_concordato"):
        out.append("Non concordata senza motivo_non_concordato: in relazione va 'senza_risposta' (atto non pervenuto); indicare il motivo vero.")
    return out
