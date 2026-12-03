"""Regole L0 della proattività locale: file, atto firmato con IBAN, esclusioni di polizza."""
from decimal import Decimal

import pytest

from app.domain.regia_proattivita import (
    CATEGORIE_VOCE,
    SOGLIA_TAG,
    TAG_DOCUMENTO,
    importo_decimale,
    valida_classificazioni,
    valuta_atto_firmato,
    valuta_esclusioni,
)

# IBAN di fantasia con checksum corretto (mod-97) e uno con checksum sbagliato.
IBAN_OK = "IT60X0542811101000000123456"
IBAN_ALTRO = "GB82WEST12345698765432"
IBAN_KO = "IT60X0542811101000000123457"


def _riga(**extra):
    base = {"document_id": "d1", "tag": "fattura", "confidenza": 0.9, "fonte": "testo", "pagina": 1, "motivo": "intestazione"}
    return {**base, **extra}


def test_a_confident_known_tag_is_applied():
    (row,) = valida_classificazioni({"classificazioni": [_riga()]})
    assert row["tag"] == "fattura" and row["applicato"] is True and row["fonte"] == "testo"


@pytest.mark.parametrize(
    "extra",
    [
        {"tag": "fattura_inventata"},
        {"confidenza": 1.4},
        {"confidenza": -0.1},
        {"confidenza": "alta"},
        {"confidenza": float("nan")},
        {"document_id": ""},
        {"document_id": None},
    ],
)
def test_unusable_rows_are_dropped(extra):
    assert valida_classificazioni({"classificazioni": [_riga(**extra)]}) == []


def test_low_confidence_or_altro_is_a_suggestion_not_a_tag():
    rows = valida_classificazioni(
        {"classificazioni": [_riga(confidenza=SOGLIA_TAG - 0.01), _riga(document_id="d2", tag="altro", confidenza=0.99)]}
    )
    assert [row["applicato"] for row in rows] == [False, False]


def test_each_document_is_classified_once_and_the_source_is_normalised():
    rows = valida_classificazioni(
        {"classificazioni": [_riga(), _riga(tag="polizza"), _riga(document_id="d2", fonte="telepatia", pagina=0)]}
    )
    assert [row["document_id"] for row in rows] == ["d1", "d2"]
    assert rows[0]["tag"] == "fattura"
    assert rows[1]["fonte"] == "testo" and rows[1]["pagina"] is None


def test_the_taxonomy_matches_the_tags_the_app_already_uses():
    # `AutoTaggingService.PhotoType.tagId`: i tag dell'agente e del perito si confrontano.
    for tag in ("fattura", "preventivo", "foto_bene", "foto_componente", "foto_ubicazione_rischio", "atto_da_firmare"):
        assert tag in TAG_DOCUMENTO


@pytest.mark.parametrize(
    "value,expected",
    [("1.234,56", "1234.56"), ("1234.5", "1234.50"), (250, "250.00"), ("€ 99,9", "99.90"), ("0", "0.00")],
)
def test_amounts_are_read_the_italian_way(value, expected):
    assert importo_decimale(value) == Decimal(expected)


@pytest.mark.parametrize("value", [None, True, "abc", "-5", "", float("inf")])
def test_unreadable_or_negative_amounts_are_none(value):
    assert importo_decimale(value) is None


def _atto(**extra):
    base = {"e_atto": True, "firmato": True, "iban": IBAN_OK, "intestatario": "Mario Rossi", "importo": "1.200,00"}
    return {**base, **extra}


def _valuta(output, *, titolari=("Mario Rossi", None), precedente=None, atteso=Decimal("1200.00")):
    return valuta_atto_firmato(output, titolari=titolari, iban_precedente=precedente, importo_atteso=atteso)


def test_a_signed_act_with_a_matching_iban_is_ready_for_review():
    decision = _valuta(_atto())
    assert decision.pronto and decision.questione is None
    assert decision.iban == IBAN_OK and decision.importo == Decimal("1200.00")
    assert decision.controlli["iban_mod97"] is True and decision.controlli["intestatario_coerente"] is True


def test_spaces_and_case_in_the_iban_do_not_matter():
    assert _valuta(_atto(iban="it60 x054 2811 1010 0000 0123 456")).pronto


def test_the_holder_may_be_the_policyholder_or_the_insured():
    assert _valuta(_atto(intestatario="MARIO  ROSSI"), titolari=("Altra Srl", "Mario Rossi")).pronto


@pytest.mark.parametrize(
    "output,kwargs,tipo",
    [
        (_atto(e_atto=False), {}, "atto_non_riconosciuto"),
        (_atto(e_atto=None), {}, "atto_non_riconosciuto"),
        (_atto(firmato=False), {}, "atto_non_firmato"),
        (_atto(firmato=None), {}, "atto_non_firmato"),
        (_atto(iban=None), {}, "iban_non_valido"),
        (_atto(iban=IBAN_KO), {}, "iban_non_valido"),
        (_atto(intestatario="Luigi Bianchi"), {}, "beneficiario_terzo"),
        (_atto(intestatario=None), {}, "beneficiario_terzo"),
        (_atto(), {"titolari": (None, "")}, "beneficiario_terzo"),
        (_atto(iban=IBAN_ALTRO), {"precedente": IBAN_OK}, "cambio_iban"),
        (_atto(importo=None), {}, "importo_atto_mancante"),
        (_atto(importo="1.300,00"), {}, "importo_atto_diverso"),
    ],
)
def test_every_doubt_stops_at_the_perito(output, kwargs, tipo):
    decision = _valuta(output, **kwargs)
    assert not decision.pronto and decision.questione == tipo and decision.motivo


def test_without_an_estimate_the_amount_is_not_compared():
    assert _valuta(_atto(), atteso=None).pronto


def test_the_model_cannot_vouch_for_the_checksum():
    decision = _valuta(_atto(iban=IBAN_KO, iban_verificato=True))
    assert decision.questione == "iban_non_valido"


def _voce(vid, categoria):
    return {"id": vid, "descrizione": f"voce {vid}", "categoria": categoria}


def _decisioni(voci, clausole=()):
    return {d["id"]: d for d in valuta_esclusioni(voci, clausole)}


def test_direct_electrical_damage_stays_admitted():
    out = _decisioni([_voce("a", "ricambio_elettrico"), _voce("b", "manodopera"), _voce("c", "ricerca_guasto")])
    assert all(d["ammessa"] and d["motivo"] is None for d in out.values())


@pytest.mark.parametrize(
    "categoria,motivo,regola",
    [
        ("danno_immateriale", "danno_indiretto", "ESC-IMMATERIALE"),
        ("conseguenza_di_altro_guasto", "danno_indiretto", "ESC-CONSEGUENZIALE"),
        ("opera_edile_idraulica", "opere_accessorie", "ESC-OPERE"),
    ],
)
def test_immaterial_and_consequential_damage_is_excluded_by_nature(categoria, motivo, regola):
    decision = _decisioni([_voce("x", categoria)])["x"]
    assert (decision["ammessa"], decision["motivo"], decision["regola"]) == (False, motivo, regola)
    # Senza una clausola che la citi, il perito la vede «da verificare»: confidenza media.
    assert decision["confidenza"] == "media" and decision["riferimento"] is None


def test_a_policy_clause_raises_confidence_and_carries_the_reference():
    clausola = {"categoria": "danni_indiretti", "riferimento": "Art. 12", "testo": "Esclusi i danni indiretti."}
    decision = _decisioni([_voce("x", "danno_immateriale")], [clausola])["x"]
    assert decision["confidenza"] == "alta" and decision["riferimento"] == "Art. 12"


@pytest.mark.parametrize(
    "categoria",
    ["usura_vetusta", "difetto_costruttore", "lampade_valvole_tubi", "batteria_accumulatore", "software_dati", "materiale_consumo"],
)
def test_policy_dependent_exclusions_need_the_clause(categoria):
    voci = [_voce("x", categoria)]
    assert _decisioni(voci)["x"]["ammessa"] is True  # la polizza non la cita: non si inventa
    clausola = {"categoria": categoria, "riferimento": "Art. 7", "testo": "Non indennizzabile."}
    decision = _decisioni(voci, [clausola])["x"]
    assert decision["ammessa"] is False and decision["motivo"] == "non_indennizzabile"
    assert decision["confidenza"] == "alta" and decision["riferimento"] == "Art. 7"


def test_an_unknown_category_excludes_nothing():
    decision = _decisioni([_voce("x", "categoria_mai_vista")], [{"categoria": "categoria_mai_vista"}])["x"]
    assert decision["ammessa"] is True and decision["categoria"] == "altro"


def test_malformed_input_is_skipped_not_fatal():
    out = valuta_esclusioni([None, {"descrizione": "senza id"}, _voce("ok", "manodopera")], [None, "x", {"riferimento": "senza categoria"}])
    assert [d["id"] for d in out] == ["ok"]


def test_every_category_used_by_the_tables_is_in_the_vocabulary():
    for categoria in ("danno_immateriale", "conseguenza_di_altro_guasto", "opera_edile_idraulica", "usura_vetusta"):
        assert categoria in CATEGORIE_VOCE
