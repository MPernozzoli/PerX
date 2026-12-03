"""Fatturazione per sinistro dello studio Chiari: tariffa fissa per pratica chiusa.

Standard 25,00 € per sinistro, 5,00 € per le chiuse senza seguito (richiesta di chiusura dell'assicurato o di un
familiare). Il perito può fissare un importo diverso su una pratica, con motivo (override). Funzioni pure.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable

TARIFFA_STANDARD = Decimal("25.00")
TARIFFA_SENZA_SEGUITO = Decimal("5.00")
# Codici del catalogo frasi (`chiari_frasi.NEGATIVE`) che chiudono la pratica senza seguito.
CODICI_SENZA_SEGUITO = ("chiusura_senza_seguito", "chiusura_richiesta_da_familiare")
MOTIVO_MAX = 300


def _dec(valore: Any, nome: str = "importo") -> Decimal:
    try:
        d = Decimal(str(valore).replace(",", "."))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{nome} non valido") from exc
    if d < 0:
        raise ValueError(f"{nome} non può essere negativo")
    return d.quantize(Decimal("0.01"))


def tariffe(impostazioni: Any = None) -> dict[str, Decimal]:
    """Tariffe dello studio (`settings_json["fatturazione"]`), con i default Chiari."""
    grezzo = impostazioni if isinstance(impostazioni, dict) else {}
    out = {"standard": TARIFFA_STANDARD, "senza_seguito": TARIFFA_SENZA_SEGUITO}
    for chiave in out:
        if grezzo.get(chiave) is not None:
            try:
                out[chiave] = _dec(grezzo[chiave], chiave)
            except ValueError:
                pass
    return out


def senza_seguito(motivo_negativa: str | None) -> bool:
    return motivo_negativa in CODICI_SENZA_SEGUITO


def override_valido(importo: Any, motivo: str | None, chi: str, quando: datetime | None = None) -> dict[str, Any]:
    """Importo fuori standard: serve un motivo (come nel cruscotto, dove spiega perché non è la tariffa)."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Serve il motivo di un importo fuori standard")
    return {
        "importo": float(_dec(importo)),
        "motivo": motivo[:MOTIVO_MAX],
        "da": chi,
        "data": (quando or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
    }


def importo_pratica(
    *, override: Any = None, motivo_negativa: str | None = None, impostazioni: Any = None
) -> tuple[Decimal, bool]:
    """(importo, fuori_standard). L'override del perito vince sulla tariffa."""
    t = tariffe(impostazioni)
    if isinstance(override, dict) and override.get("importo") is not None:
        try:
            return _dec(override["importo"]), True
        except ValueError:
            pass
    return (t["senza_seguito"] if senza_seguito(motivo_negativa) else t["standard"]), False


def riepilogo(voci: Iterable[dict[str, Any]], impostazioni: Any = None) -> dict[str, Any]:
    """Aggrega le pratiche chiuse: ciascuna voce ha `override` e `motivo_negativa` opzionali."""
    totale = Decimal("0.00")
    n = senza = fuori = 0
    for voce in voci:
        importo, fuori_standard = importo_pratica(
            override=voce.get("override"), motivo_negativa=voce.get("motivo_negativa"), impostazioni=impostazioni
        )
        totale += importo
        n += 1
        senza += 1 if senza_seguito(voce.get("motivo_negativa")) else 0
        fuori += 1 if fuori_standard else 0
    t = tariffe(impostazioni)
    return {
        "chiusi": n,
        "senza_seguito": senza,
        "fuori_standard": fuori,
        "fatturato": float(totale),
        "tariffa_standard": float(t["standard"]),
        "tariffa_senza_seguito": float(t["senza_seguito"]),
    }
