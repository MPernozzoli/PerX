"""Passaggi di lavorazione di una pratica: che cosa è già stato fatto e che cosa si può fare ora.

Stesso modello della repo Sinistri Chiari (`dbio.PASSAGGI`): per ogni pratica, lo stato di ciò che va
compilato sui sistemi. Servono a tre cose:
- far sapere a chi lavora (agente locale, cloud, estensione, perito) che cosa è fatto e che cosa no:
  un passaggio `pronto` non si rifà, uno `parziale` si completa, gli altri si fanno;
- bloccare le fasi fuori ordine (stima senza scarico, atto senza stima, chiusura senza le sue fasi);
- mostrare l'avanzamento nella UI.
Funzioni pure: nessun accesso al database.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

PASSAGGI: tuple[tuple[str, str], ...] = (
    ("scheda_sf", "Scheda SF"),
    ("download", "Download documenti e foto"),
    ("lettura", "Lettura documenti"),
    ("reclaim", "ReClaim"),
    ("perizia_sf", "Perizia SF"),
    ("pagina_sf", "Pagina SF"),
    ("caricamento", "Caricamento documenti"),
    ("documenti", "Selezione documenti"),
    ("foto", "Selezione foto"),
    ("chiusura_sf", "Chiusura Salesforce"),
)
ETICHETTE = dict(PASSAGGI)
STATI = ("non_compilato", "in_compilazione", "parziale", "pronto", "errore")

# Lo scarico del sinistro: lettura della pagina SF, documenti e foto. Senza, non si stima.
SCARICO = ("scheda_sf", "download")
# Le fasi di chiusura: tutte, con successo, prima di registrare la pratica come chiusa.
CHIUSURA = ("reclaim", "perizia_sf", "pagina_sf", "caricamento", "documenti", "foto", "chiusura_sf")

AZIONI = ("stima", "invio_atto", "chiusura")


class PassaggioError(ValueError):
    pass


def _ora(quando: datetime | None) -> str:
    return (quando or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def normalizza(passaggi: Any) -> dict[str, dict[str, Any]]:
    """Dizionario completo dei passaggi noti; i valori non riconosciuti diventano `non_compilato`."""
    grezzo = passaggi if isinstance(passaggi, dict) else {}
    risultato: dict[str, dict[str, Any]] = {}
    for pid, _etichetta in PASSAGGI:
        voce = grezzo.get(pid)
        stato = voce.get("stato") if isinstance(voce, dict) else None
        if stato not in STATI:
            risultato[pid] = {"stato": "non_compilato"}
        else:
            risultato[pid] = dict(voce)
    return risultato


def tracciati(passaggi: Any) -> bool:
    """La pratica è seguita dai passaggi solo se ne porta già qualcuno (l'estensione li crea con il sinistro).

    Una pratica nata altrove (inserita a mano) non ha uno scarico da attendere: nessun blocco.
    """
    return isinstance(passaggi, dict) and any(pid in passaggi for pid, _ in PASSAGGI)


def imposta(
    passaggi: Any,
    pid: str,
    stato: str,
    *,
    chi: str,
    nota: str | None = None,
    quando: datetime | None = None,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Imposta lo stato di un passaggio. Ritorna (passaggi, cambiato).

    Un `in_compilazione` automatico non declassa un `pronto`, e un `pronto` messo dal perito
    non lo cambia un agente: il lavoro fatto non si rifà e la scelta del perito vale.
    """
    if pid not in ETICHETTE:
        raise PassaggioError(f"Passaggio sconosciuto: {pid}")
    if stato not in STATI:
        raise PassaggioError(f"Stato del passaggio non valido: {stato}")
    attuale = normalizza(passaggi)
    corrente = attuale[pid]
    del_perito = chi.startswith("perito")
    if corrente["stato"] == stato:
        return attuale, False
    if not del_perito:
        if corrente["stato"] == "pronto" and stato in ("in_compilazione", "non_compilato", "errore"):
            return attuale, False
        if str(corrente.get("da", "")).startswith("perito") and corrente["stato"] == "pronto":
            return attuale, False
    voce: dict[str, Any] = {"stato": stato, "da": chi, "data": _ora(quando)}
    if nota and nota.strip():
        voce["nota"] = nota.strip()[:300]
    attuale[pid] = voce
    return attuale, True


def inizializza(passaggi: Any = None, *, chi: str = "sistema", quando: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Tutti i passaggi `non_compilato`, senza toccare quelli già presenti."""
    attuale = normalizza(passaggi)
    for pid, voce in attuale.items():
        if "data" not in voce:
            attuale[pid] = {"stato": "non_compilato", "da": chi, "data": _ora(quando)}
    return attuale


def blocchi(azione: str, passaggi: Any, *, ha_stima: bool = False) -> list[str]:
    """Che cosa impedisce l'azione, a parole. Lista vuota: si può fare.

    - `stima`: lo scarico (scheda SF, documenti e foto) deve essere pronto;
    - `invio_atto`: serve una stima salvata;
    - `chiusura`: tutte le fasi di chiusura devono essere pronte.
    """
    if azione not in AZIONI:
        raise PassaggioError(f"Azione sconosciuta: {azione}")
    if not tracciati(passaggi):
        return []
    if azione == "invio_atto":
        return [] if ha_stima else ["Manca una stima salvata"]
    attuale = normalizza(passaggi)
    richiesti = SCARICO if azione == "stima" else CHIUSURA
    mancano = [pid for pid in richiesti if attuale[pid]["stato"] != "pronto"]
    return [f"{ETICHETTE[pid]}: {attuale[pid]['stato'].replace('_', ' ')}" for pid in mancano]


def da_fare(passaggi: Any, ids: tuple[str, ...] | list[str]) -> list[dict[str, str]]:
    """Per un agente: per ogni passaggio, `salta` (pronto), `completa` (parziale) o `fai`."""
    attuale = normalizza(passaggi)
    risultato = []
    for pid in ids:
        if pid not in ETICHETTE:
            continue
        stato = attuale[pid]["stato"]
        if stato == "pronto":
            azione = "salta"
        elif stato == "parziale":
            azione = "completa"
        else:
            azione = "fai"
        risultato.append({"id": pid, "etichetta": ETICHETTE[pid], "stato": stato, "azione": azione})
    return risultato


# Che cosa sta facendo l'agente, in parole, per l'avanzamento in tempo reale.
AVANZAMENTO_LAVORO = {
    "classifica_mail": "Leggo e classifico la mail",
    "classifica_documento": "Analizzo i documenti",
    "bozza_perizia": "Valuto la stima",
    "verifica_atto_firmato": "Verifico l'atto firmato",
    "compila_portale": "L'estensione sta lavorando sul portale",
    "scarica_sinistro": "Scarico documenti e foto dal sinistro",
}


def avanzamento(
    passaggi: Any,
    *,
    lavoro_tipo: str | None,
    lavoro_stato: str | None,
    ha_stima: bool,
) -> dict[str, Any]:
    """Etichetta dell'attività in corso e conteggio dei passaggi pronti."""
    attuale = normalizza(passaggi)
    pronti = sum(1 for voce in attuale.values() if voce["stato"] == "pronto")
    in_corso = lavoro_stato in ("pending", "processing")
    if in_corso and lavoro_tipo:
        attivita = AVANZAMENTO_LAVORO.get(lavoro_tipo, "Lavoro in corso")
        if lavoro_stato == "pending":
            attivita = f"In coda: {attivita[0].lower()}{attivita[1:]}"
    else:
        attivita = None
    return {
        "attivita": attivita,
        "in_corso": in_corso,
        "pronti": pronti,
        "totale": len(PASSAGGI),
        "blocchi": {azione: blocchi(azione, passaggi, ha_stima=ha_stima) for azione in AZIONI},
    }
