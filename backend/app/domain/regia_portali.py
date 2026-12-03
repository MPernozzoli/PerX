"""Sessioni dei portali (Salesforce, ReClaim) e controlli della coda dell'estensione.

Porta in PerX ciò che il cruscotto di Sinistri Chiari sa da sempre (`leggi_portali`, `registra_portale`,
`attendi_portale`, `imposta_coda`): l'estensione ha bisogno di Salesforce connesso per scaricare e lavorare, e di
ReClaim connesso per le chiusure. Senza sessione la pratica non è in errore: aspetta, e il perito deve saperlo.
Funzioni pure.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

PORTALI = ("salesforce", "reclaim")
NOMI = {"salesforce": "Salesforce", "reclaim": "ReClaim"}
STATI_REGISTRABILI = ("attiva", "scaduta", "assente", "conferma")
SEGUE = ("aperture", "chiusure", "entrambe")

# Lavori della coda unica di Chrome → portali di cui hanno bisogno.
FASI_CHIUSURA = ("chiusura",)


def _ora(quando: datetime | None = None) -> str:
    return (quando or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def richiesti(job_type: str | None, phase: str | None, input_json: Any = None) -> tuple[str, ...]:
    """Portali necessari a un lavoro Chrome. Nessuno per i lavori che non usano l'estensione.

    Scarico e apertura: Salesforce. Chiusura: Salesforce e ReClaim (ReClaim serve solo qui).
    """
    if job_type not in ("scarica_sinistro", "compila_portale"):
        return ()
    dati = input_json if isinstance(input_json, dict) else {}
    chiusura = phase in FASI_CHIUSURA or dati.get("fase") in FASI_CHIUSURA or dati.get("tipo") == "chiusura"
    return ("salesforce", "reclaim") if chiusura else ("salesforce",)


def normalizza(stato: Any) -> dict[str, dict[str, Any]]:
    grezzo = stato if isinstance(stato, dict) else {}
    risultato = {}
    for nome in PORTALI:
        voce = grezzo.get(nome) if isinstance(grezzo.get(nome), dict) else {}
        risultato[nome] = {
            "attiva": bool(voce.get("attiva")),
            "fonte": str(voce.get("fonte") or ""),
            "aggiornato": str(voce.get("aggiornato") or ""),
        }
    return risultato


def registra(
    stato: Any, nome: str, nuovo: str, *, fonte: str, quando: datetime | None = None
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Registra la sessione di un portale. `nuovo`: attiva, scaduta, assente (estensione) o conferma (perito).

    Come nel cruscotto: una conferma del perito resta finché l'estensione non vede davvero il login, e un
    «assente» dell'estensione non cancella una conferma attiva del perito.
    """
    if nome not in PORTALI:
        raise ValueError(f"Portale sconosciuto: {nome}")
    if nuovo not in STATI_REGISTRABILI:
        raise ValueError(f"Stato non valido: {nuovo}")
    attuale = normalizza(stato)
    voce = attuale[nome]
    if fonte == "estensione" and nuovo == "attiva" and voce["fonte"] == "perito" and not voce["attiva"]:
        return attuale, False
    if nuovo == "assente" and voce["fonte"] == "perito" and voce["attiva"]:
        return attuale, False
    attiva = nuovo == "attiva" or (nuovo == "conferma" and fonte == "perito")
    if nuovo == "scaduta":
        attiva = False
    cambiato = voce["attiva"] != attiva or voce["fonte"] != fonte
    attuale[nome] = {"attiva": attiva, "fonte": fonte, "aggiornato": _ora(quando)}
    return attuale, cambiato


def mancanti(necessari: tuple[str, ...], stato: Any) -> list[str]:
    attuale = normalizza(stato)
    return [nome for nome in necessari if not attuale[nome]["attiva"]]


def nota_attesa(nomi: list[str]) -> str:
    """La frase che il perito legge: che cosa deve fare."""
    if not nomi:
        return ""
    if nomi == ["reclaim"]:
        return "Serve il login su ReClaim: la chiusura è ferma finché non accedi."
    elenco = " e ".join(NOMI[n] for n in nomi)
    return f"Serve il login su {elenco}: le pratiche aspettano che tu acceda."


def testo_di_sessione(testo: str | None) -> str | None:
    """Riconosce da un messaggio d'errore dell'estensione quale sessione è scaduta."""
    t = (testo or "").lower()
    if "reclaim" in t and any(x in t for x in ("sessione", "login", "accedi", "scheda reclaim")):
        return "reclaim"
    if any(x in t for x in ("sessione salesforce", "sessione scaduta", "login.salesforce")):
        return "salesforce"
    return None


def coda_normalizzata(coda: Any) -> dict[str, Any]:
    grezzo = coda if isinstance(coda, dict) else {}
    segue = grezzo.get("segue")
    ostacolo = grezzo.get("ostacolo") if isinstance(grezzo.get("ostacolo"), dict) else None
    return {
        "sospesa": bool(grezzo.get("sospesa")),
        "segue": segue if segue in SEGUE else "entrambe",
        "ostacolo": ostacolo,
    }


def segue_ammette(segue: str, phase: str | None) -> bool:
    """«Solo aperture» / «Solo chiusure»: un download nuovo non deve occupare l'unico slot Chrome in modalità chiusure."""
    chiusura = phase in FASI_CHIUSURA
    if segue == "aperture":
        return not chiusura
    if segue == "chiusure":
        return chiusura
    return True
