"""Scala dei modelli e arbitraggio delle risorse. Vale per ogni tenant."""
from __future__ import annotations

from app.domain.regia_invariants import iban_mod97_ok
from app.domain.regia_proattivita import valida_classificazioni

MAX_TENTATIVI = 3
LEASE_SECONDS = 120

CLASSI_MAIL = frozenset({"atto_firmato", "sollecito", "contestazione", "iban", "altro"})

# Livelli che oggi hanno un worker: il Mac (regole e Apple Intelligence). Salire a un livello che
# nessuno serve lascerebbe il lavoro in coda per sempre, e con lui bloccata la pratica (un solo
# lavoro aperto per pratica). Quando esisteranno L2/L3 si estende questa tupla, non la tabella.
LIVELLI_SERVITI = ("L0", "L1")

# Compito → livello di partenza, dove sale, risorsa.
COMPITI: dict[str, dict] = {
    "classifica_mail": {"start": "L1", "climb": ("L3",), "resource": "modello_locale"},
    "estrai_iban": {"start": "L1", "climb": ("L2", "L4"), "resource": "modello_locale"},
    "tipo_foto": {"start": "L1", "climb": ("L2",), "resource": "modello_locale"},
    "leggi_polizza": {"start": "L2", "climb": ("L3",), "resource": "modello_locale"},
    "input_stima": {"start": "L2", "climb": ("L3",), "resource": "modello_locale"},
    "importi": {"start": "L0", "climb": (), "resource": "nessuna"},
    # Proattività locale (prima versione): solo L1 sul Mac, senza salire. Se il modello non basta
    # dopo i tentativi il passo diventa una Questione, non finisce su un modello non servito.
    "classifica_documento": {"start": "L1", "climb": (), "resource": "modello_locale"},
    "verifica_atto_firmato": {"start": "L1", "climb": (), "resource": "modello_locale"},
    "bozza_perizia": {"start": "L1", "climb": (), "resource": "modello_locale"},
    "giudizio": {"start": "L3", "climb": ("L4",), "resource": "cloud"},
    "compila_portale": {"start": "L0", "climb": (), "resource": "chrome"},
    # Scarico del sinistro nuovo (scheda SF, documenti, foto): lo fa l'estensione dalla coda unica.
    "scarica_sinistro": {"start": "L0", "climb": (), "resource": "chrome"},
    "approvazione": {"start": "L4", "climb": (), "resource": "perito"},
}

# Prima dell'invio dell'atto, dopo l'invio, in chiusura. Stesse uscite della coda.
ESITI_FASE = {
    "nuovo_incarico": "DAL_PERITO",
    "atto_inviato": "STIMA_DA_RIVEDERE",
    "chiusura": "CHIUSURA_DA_RIVEDERE",
}

CAPACITA = {"chrome": 1, "modello_locale": 1}


def catena(compito: str, serviti: tuple[str, ...] = LIVELLI_SERVITI) -> list[str]:
    spec = COMPITI[compito]
    chain = [spec["start"], *spec["climb"]]
    return [level for level in chain if level in serviti] or [spec["start"]]


def livello(compito: str, tentativi: int, *, sale: bool, serviti: tuple[str, ...] = LIVELLI_SERVITI) -> str | None:
    """Livello da usare. None: il passo va al perito come Questione."""
    if compito not in COMPITI or tentativi >= MAX_TENTATIVI:
        return None
    chain = catena(compito, serviti)
    index = min(tentativi, len(chain) - 1) if sale else 0
    chosen = chain[index]
    if chosen == "L4":
        return None
    return chosen


def esito_fase(phase: str | None) -> str:
    return ESITI_FASE.get(phase or "", "DAL_PERITO")


def risorsa_libera(resource: str | None, occupati: int, *, mac_libero: bool) -> bool:
    if resource == "perito":
        return False
    if resource == "modello_locale" and not mac_libero:
        return False
    cap = CAPACITA.get(resource or "")
    if cap is None:
        return True
    return occupati < cap


def controllo_l0(compito: str, output: dict) -> bool:
    if compito == "classifica_mail":
        return output.get("classe") in CLASSI_MAIL
    if compito == "estrai_iban":
        return iban_mod97_ok(str(output.get("iban") or ""))
    if compito == "importi":
        return output.get("liquidabile") is not None
    if compito == "classifica_documento":
        return bool(valida_classificazioni(output))
    if compito == "verifica_atto_firmato":
        return isinstance(output.get("e_atto"), bool)
    if compito == "bozza_perizia":
        if output.get("parziale") is True:
            # Dati insufficienti: nessuna revisione inventata, ma il lavoro dice che cosa manca.
            mancanti = output.get("mancanti")
            return isinstance(mancanti, list) and any(isinstance(m, str) and m.strip() for m in mancanti)
        return (
            isinstance(output.get("revision_number"), int)
            and not isinstance(output.get("revision_number"), bool)
            and output.get("liquidabile") is not None
        )
    return bool(output)


def istruzioni(regole: list[str]) -> str:
    lines = [rule.strip() for rule in regole if rule and rule.strip()]
    if not lines:
        return ""
    body = "\n".join(f"- {line}" for line in lines)
    return f"Regole del perito, da rispettare:\n{body}"
