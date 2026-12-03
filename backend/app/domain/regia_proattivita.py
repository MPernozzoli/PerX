"""Regole deterministiche della proattività locale (L0), valide per ogni tenant.

Il modello sul dispositivo legge e propone; qui si decide che cosa è accettabile.
Nulla di questo modulo parla con il database o con un modello: sono funzioni pure,
testabili, e il backend le riapplica anche all'uscita di un worker, di cui non si fida.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from app.domain.regia_invariants import beneficiario_e_contraente, iban_richiede_questione

# --- Classificazione dei file -------------------------------------------------------------------

# Gli identificativi coincidono con i tag che l'app già usa per i file di una pratica
# (`AutoTaggingService.PhotoType`), così un tag dell'agente e uno del perito sono confrontabili.
TAG_DOCUMENTO: frozenset[str] = frozenset(
    {
        "denuncia",
        "polizza",
        "fattura",
        "preventivo",
        "incarico",
        "atto_da_firmare",
        "atto_firmato",
        "relazione",
        "foto_ubicazione_rischio",
        "foto_ubicazione_tecnico",
        "foto_ubicazione_amministratore",
        "foto_ubicazione_altra",
        "foto_bene",
        "foto_componente",
        "foto_ripristino",
        "foto_test_funzionale",
        "test_strumentale",
        "altro",
    }
)
TAG_FOTO: frozenset[str] = frozenset(tag for tag in TAG_DOCUMENTO if tag.startswith("foto_"))
FONTI_LETTURA: frozenset[str] = frozenset({"testo", "ocr", "immagine", "nome_file"})
# Sotto questa confidenza il tag è solo un suggerimento: non diventa il tag del file.
SOGLIA_TAG = 0.7


def _confidenza(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number < 0 or number > 1:  # NaN o fuori scala
        return None
    return number


def valida_classificazione(item: Any) -> dict[str, Any] | None:
    """Una riga dell'uscita del modello, oppure None se non è utilizzabile."""
    if not isinstance(item, dict):
        return None
    document_id = item.get("document_id")
    tag = item.get("tag")
    confidenza = _confidenza(item.get("confidenza"))
    if not isinstance(document_id, str) or not document_id or tag not in TAG_DOCUMENTO or confidenza is None:
        return None
    fonte = item.get("fonte") if item.get("fonte") in FONTI_LETTURA else "testo"
    pagina = item.get("pagina")
    return {
        "document_id": document_id,
        "tag": tag,
        "confidenza": round(confidenza, 3),
        "fonte": fonte,
        "pagina": pagina if isinstance(pagina, int) and pagina > 0 else None,
        "motivo": str(item.get("motivo") or "")[:240],
        "applicato": confidenza >= SOGLIA_TAG and tag != "altro",
    }


def valida_classificazioni(output: dict) -> list[dict[str, Any]]:
    righe = output.get("classificazioni") if isinstance(output, dict) else None
    if not isinstance(righe, list):
        return []
    visti: set[str] = set()
    valide: list[dict[str, Any]] = []
    for item in righe:
        riga = valida_classificazione(item)
        if riga is None or riga["document_id"] in visti:
            continue
        visti.add(riga["document_id"])
        valide.append(riga)
    return valide


# --- Atto firmato e IBAN ------------------------------------------------------------------------


def importo_decimale(value: Any) -> Decimal | None:
    """Importo in euro da un numero o da un testo (anche all'italiana: 1.234,56)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        text = str(value)
    else:
        text = str(value).strip().replace("€", "").replace(" ", "")
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite() or number < 0:
        return None
    return number.quantize(Decimal("0.01"))


@dataclass(frozen=True)
class DecisioneAtto:
    pronto: bool
    questione: str | None = None
    motivo: str = ""
    iban: str | None = None
    beneficiario: str | None = None
    importo: Decimal | None = None
    controlli: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "pronto": self.pronto,
            "questione": self.questione,
            "motivo": self.motivo,
            "iban": self.iban,
            "beneficiario": self.beneficiario,
            "importo": str(self.importo) if self.importo is not None else None,
            "controlli": self.controlli,
        }


def chiusura_automatica_ammessa(
    decisione: DecisioneAtto,
    *,
    stima_approvata: bool,
    questioni_aperte: int,
    avvisi: int = 0,
) -> tuple[bool, str]:
    """Una chiusura senza problemi parte da sola: atto firmato, IBAN confermato dalle prove, stima approvata.

    Tutto il resto (stima non approvata, avvisi dell'agente, Questioni aperte, IBAN cambiato o di terzi,
    importo diverso) resta una proposta che il perito conferma. Il modello non decide mai questo.
    """
    if not decisione.pronto or decisione.questione:
        return False, "La verifica dell'atto non è pulita"
    if not all(decisione.controlli.get(nome) for nome in ("e_atto", "firmato")):
        return False, "L'atto non risulta firmato"
    if not stima_approvata:
        return False, "La stima non è approvata dal perito"
    if questioni_aperte:
        return False, "Ci sono Questioni aperte sulla pratica"
    if avvisi:
        return False, "L'agente ha segnalato avvisi sull'atto"
    return True, "Atto firmato, IBAN confermato e stima approvata"


def valida_escalation(value: Any) -> dict[str, str] | None:
    """L'escalation la propone il modello, con un motivo che il perito possa leggere.

    Margine volutamente ampio: il tipo è libero (contestazione, richiesta di chiarimenti, minaccia di
    revoca…), ma senza un motivo scritto non si apre nulla.
    """
    if not isinstance(value, dict):
        return None
    motivo = value.get("motivo")
    if not isinstance(motivo, str) or len(motivo.strip()) < 8:
        return None
    tipo = value.get("tipo")
    tipo = re.sub(r"[^a-z0-9_]+", "_", tipo.strip().lower())[:40].strip("_") if isinstance(tipo, str) else ""
    return {"tipo": tipo or "da_valutare", "motivo": motivo.strip()[:400]}


def valuta_atto_firmato(
    output: dict[str, Any],
    *,
    titolari: Iterable[str | None],
    iban_precedente: str | None,
    importo_atteso: Decimal | None,
) -> DecisioneAtto:
    """Decide se la chiusura può essere preparata o se serve il perito.

    Il modello dice che cosa ha letto; qui si verifica. Ogni dubbio è una Questione:
    la chiusura non viene mai eseguita, al massimo preparata per la revisione del perito.
    """
    iban = "".join(str(output.get("iban") or "").split()).upper() or None
    beneficiario = (str(output.get("intestatario") or "").strip() or None)
    importo = importo_decimale(output.get("importo"))
    controlli: dict[str, Any] = {
        "e_atto": output.get("e_atto") is True,
        "firmato": output.get("firmato") is True,
    }

    def ferma(tipo: str, motivo: str) -> DecisioneAtto:
        return DecisioneAtto(False, tipo, motivo, iban, beneficiario, importo, controlli)

    if output.get("e_atto") is not True:
        return ferma("atto_non_riconosciuto", "L'allegato non risulta un atto di liquidazione.")
    if output.get("firmato") is not True:
        return ferma("atto_non_firmato", "Non risulta la firma dell'assicurato sull'atto.")
    if not iban:
        return ferma("iban_non_valido", "L'atto non riporta un IBAN leggibile.")

    nomi = [nome for nome in titolari if nome and nome.strip()]
    corrisponde = None
    if beneficiario and nomi:
        corrisponde = any(beneficiario_e_contraente(beneficiario, nome) is True for nome in nomi)
    tipo = iban_richiede_questione(
        iban_precedente=iban_precedente,
        iban_nuovo=iban,
        beneficiario_e_intestatario=corrisponde,
    )
    controlli["iban_mod97"] = tipo != "iban_non_valido"
    controlli["intestatario_coerente"] = corrisponde
    if tipo:
        messaggi = {
            "iban_non_valido": "L'IBAN dell'atto non supera il controllo mod-97.",
            "cambio_iban": "L'IBAN dell'atto è diverso da quello già registrato per la pratica.",
            "beneficiario_terzo": "L'intestatario dell'IBAN non coincide con quello della pratica.",
        }
        return ferma(tipo, messaggi.get(tipo, "L'IBAN dell'atto va verificato dal perito."))
    if importo is None:
        return ferma("importo_atto_mancante", "L'atto non riporta un importo leggibile.")
    controlli["importo_atteso"] = str(importo_atteso) if importo_atteso is not None else None
    if importo_atteso is not None and abs(importo - importo_atteso) > Decimal("0.01"):
        return ferma("importo_atto_diverso", "L'importo dell'atto non coincide con la stima in revisione.")
    return DecisioneAtto(True, None, "Atto firmato, IBAN verificato.", iban, beneficiario, importo, controlli)


# --- Esclusioni di polizza per il fenomeno elettrico --------------------------------------------

# Categorie di una voce di danno, assegnate dal modello su un elenco chiuso. Che cosa significhino
# per l'indennizzo lo decide la tabella sotto, non il modello.
CATEGORIE_VOCE: frozenset[str] = frozenset(
    {
        "ricambio_elettrico",
        "manodopera",
        "trasporto_smontaggio",
        "ricerca_guasto",
        "materiale_consumo",
        "lampade_valvole_tubi",
        "batteria_accumulatore",
        "software_dati",
        "opera_edile_idraulica",
        "danno_immateriale",
        "conseguenza_di_altro_guasto",
        "usura_vetusta",
        "difetto_costruttore",
        "altro",
    }
)

# Valori di `MotivoEsclusione` nell'app (`StimaModels.swift`): la stima li legge così.
MOTIVO_INDIRETTO = "danno_indiretto"
MOTIVO_NON_INDENNIZZABILE = "non_indennizzabile"
MOTIVO_OPERE = "opere_accessorie"

# Escluse per natura, anche senza una clausola che le citi: il perito le vede comunque segnate
# come «da verificare» (confidenza media), perché il riferimento di polizza non è stato trovato.
_ESCLUSE_PER_NATURA: dict[str, tuple[str, str, str]] = {
    "danno_immateriale": (MOTIVO_INDIRETTO, "ESC-IMMATERIALE", "Danno immateriale (mancato guadagno, fermo, dati)."),
    "conseguenza_di_altro_guasto": (
        MOTIVO_INDIRETTO,
        "ESC-CONSEGUENZIALE",
        "Danno conseguenziale al guasto di altri componenti, non effetto diretto dell'evento.",
    ),
    "opera_edile_idraulica": (MOTIVO_OPERE, "ESC-OPERE", "Opera edile o idraulica accessoria."),
}
# Escluse solo se la polizza le cita: senza una clausola estratta restano ammesse.
_ESCLUSE_SE_IN_POLIZZA: dict[str, tuple[str, str]] = {
    "usura_vetusta": (MOTIVO_NON_INDENNIZZABILE, "ESC-USURA"),
    "difetto_costruttore": (MOTIVO_NON_INDENNIZZABILE, "ESC-DIFETTO"),
    "lampade_valvole_tubi": (MOTIVO_NON_INDENNIZZABILE, "ESC-LAMPADE"),
    "batteria_accumulatore": (MOTIVO_NON_INDENNIZZABILE, "ESC-BATTERIE"),
    "software_dati": (MOTIVO_NON_INDENNIZZABILE, "ESC-SOFTWARE"),
    "materiale_consumo": (MOTIVO_NON_INDENNIZZABILE, "ESC-CONSUMO"),
}
# Una clausola «danni indiretti» in polizza copre anche le voci escluse per natura.
_CLAUSOLE_EQUIVALENTI: dict[str, tuple[str, ...]] = {
    "danno_immateriale": ("danno_immateriale", "danni_indiretti"),
    "conseguenza_di_altro_guasto": ("conseguenza_di_altro_guasto", "danni_indiretti"),
    "opera_edile_idraulica": ("opera_edile_idraulica",),
}


# Categorie con cui il modello etichetta una clausola di esclusione letta in polizza.
CATEGORIE_CLAUSOLA: frozenset[str] = frozenset(
    {"danni_indiretti", *_ESCLUSE_PER_NATURA, *_ESCLUSE_SE_IN_POLIZZA}
)


def _clausole_per_categoria(clausole: Iterable[Any]) -> dict[str, dict[str, str]]:
    trovate: dict[str, dict[str, str]] = {}
    for clausola in clausole or []:
        if not isinstance(clausola, dict):
            continue
        categoria = str(clausola.get("categoria") or "").strip()
        if categoria:
            trovate.setdefault(
                categoria,
                {
                    "riferimento": str(clausola.get("riferimento") or "").strip()[:120],
                    "testo": str(clausola.get("testo") or "").strip()[:400],
                },
            )
    return trovate


def valuta_esclusioni(voci: Iterable[Any], clausole_polizza: Iterable[Any]) -> list[dict[str, Any]]:
    """Per ogni voce: ammessa o no, con il motivo, la regola applicata e il riferimento.

    `clausole_polizza` sono quelle estratte dal modello dalla polizza della pratica
    (`categoria`, `riferimento`, `testo`). Una categoria sconosciuta non esclude nulla:
    resta ammessa e il perito la vede senza decisione dell'agente.
    """
    in_polizza = _clausole_per_categoria(clausole_polizza)
    decisioni: list[dict[str, Any]] = []
    for voce in voci or []:
        if not isinstance(voce, dict) or not voce.get("id"):
            continue
        categoria = voce.get("categoria") if voce.get("categoria") in CATEGORIE_VOCE else "altro"
        decisione: dict[str, Any] = {
            "id": str(voce["id"]),
            "categoria": categoria,
            "ammessa": True,
            "motivo": None,
            "regola": None,
            "riferimento": None,
            "confidenza": "nessuna",
            "nota": "",
        }
        if categoria in _ESCLUSE_PER_NATURA:
            motivo, regola, nota = _ESCLUSE_PER_NATURA[categoria]
            clausola = next(
                (in_polizza[c] for c in _CLAUSOLE_EQUIVALENTI.get(categoria, ()) if c in in_polizza), None
            )
            decisione.update(
                ammessa=False,
                motivo=motivo,
                regola=regola,
                riferimento=(clausola or {}).get("riferimento") or None,
                confidenza="alta" if clausola else "media",
                nota=(clausola or {}).get("testo") or nota,
            )
        elif categoria in _ESCLUSE_SE_IN_POLIZZA and categoria in in_polizza:
            motivo, regola = _ESCLUSE_SE_IN_POLIZZA[categoria]
            clausola = in_polizza[categoria]
            decisione.update(
                ammessa=False,
                motivo=motivo,
                regola=regola,
                riferimento=clausola["riferimento"] or None,
                confidenza="alta",
                nota=clausola["testo"],
            )
        decisioni.append(decisione)
    return decisioni


# --- Bozza di perizia ---------------------------------------------------------------------------

MAX_VOCI_BOZZA = 200
