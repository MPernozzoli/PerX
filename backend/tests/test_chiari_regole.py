"""Relazione, testi della stima, fatturazione e catalogo frasi di Chiari (dati fittizi)."""
from decimal import Decimal

from app.domain import chiari_frasi as frasi
from app.domain import chiari_fatturazione as fatt
from app.domain import chiari_testi as testi
from app.domain.chiari_relazione import controlla_relazione

RELAZIONE_OK = """
Data Sopralluogo: 03/03/2026
Pagamento a favore di: Mario Rossi
C.F. / P.Iva RSSMRA80A01H501Z
Perito: Anna Bianchi
Partite Assicurate Fabbricato Valore Nuovo
Somma Assicurata € 100.000,00 NO
Fenomeno elettrico Primo rischio € 2.000,00
Verbale di sopralluogo firmato Si
Atto di liquidazione sottoscritto Si
Importo concordato € 500,00
Modalità di pagamento Bonifico
Parere sul mantenimento Favorevole
"""


def test_relazione_ok():
    assert controlla_relazione(RELAZIONE_OK) == []


def test_relazione_segnala_i_campi_vuoti_e_il_parere_non_favorevole():
    testo = RELAZIONE_OK.replace("Perito: Anna Bianchi", "Perito: {!peritoTutor}").replace("Favorevole", "Non favorevole")
    problemi = controlla_relazione(testo)
    assert any("Perito" in p for p in problemi)
    assert any("Non favorevole" in p for p in problemi)


def test_relazione_collegati_e_beni_comuni():
    assert any("collegato" in p for p in controlla_relazione(RELAZIONE_OK, collegati=True))
    assert any("quote" in p for p in controlla_relazione(RELAZIONE_OK, beni_comuni=True))
    ok = RELAZIONE_OK + " perizia separata (sinistri collegati) ripartito in quote"
    assert controlla_relazione(ok, collegati=True, beni_comuni=True) == []


def test_relazione_negativa_richiede_la_riserva():
    assert any("riserva" in p for p in controlla_relazione(RELAZIONE_OK, negativa=True))


def test_testo_negativa_rispetta_il_limite_reclaim():
    beni = [{"nome": "televisore", "genere": "m"}]
    for caso in frasi.NEGATIVE:
        for sopralluogo in (True, False):
            testo = testi.testo_negativa(beni, sopralluogo, caso)
            assert testo and len(testo) <= testi.NOTE_RECLAIM_MAX


def test_testo_negativa_senza_caso():
    t = testi.testo_negativa([{"nome": "televisore", "genere": "m"}], True)
    assert "del televisore" in t and "non risulta indennizzabile" in t


def test_frasi_escluse_raggruppano_per_motivo():
    beni = [{"componenti": [
        {"ammessa": False, "descrizione": "Scheda", "motivo_esclusione": "danno_indiretto"},
        {"ammessa": False, "descrizione": "Alimentatore", "motivo_esclusione": "danno_indiretto"},
        {"ammessa": True, "descrizione": "Altro"},
    ]}]
    out = testi.frasi_escluse(beni)
    assert out == [f"Non sono state riconosciute le voci relative a scheda e alimentatore, {testi.FRASI_ESCLUSIONE['danno_indiretto']}."]


def test_accompagnatoria_negativa_solo_per_stime_nuove():
    assert testi.accompagnatoria_negativa({}) == ""
    assert testi.accompagnatoria_negativa({"testi_v3": True}).startswith("ATTO CONSERVATIVO.")


def test_importo_gia_proposto_non_si_abbassa():
    record = {"atti_inviati": [{"importo": "500.00"}, {"importo": "300"}]}
    assert testi.importo_gia_proposto(record) == Decimal("500.00")
    assert testi.avviso_importo_inferiore(record, "400.00")
    assert testi.avviso_importo_inferiore(record, "500.00") is None
    assert testi.avviso_importo_inferiore({}, "10") is None


def test_conclusioni_extra_riempie_le_note():
    cod = next(c for c, t in frasi.NOTE_CASI.items() if "{" not in t)
    assert frasi.NOTE_CASI[cod] in testi.conclusioni_extra({"note_casi": [cod]})


def test_avvisi_relazione_somma_assicurata_uguale_al_massimale():
    c = {"perizia": {"somma_assicurata": 2000, "pagamento": {"beneficiario": "X"}}, "garanzie": [{"massimale": 2000}]}
    assert any("coincide" in a for a in testi.avvisi_relazione(c))


def test_tariffa_standard_e_senza_seguito():
    assert fatt.importo_pratica() == (Decimal("25.00"), False)
    assert fatt.importo_pratica(motivo_negativa="chiusura_senza_seguito") == (Decimal("5.00"), False)
    assert fatt.importo_pratica(motivo_negativa="chiusura_richiesta_da_familiare")[0] == Decimal("5.00")
    assert fatt.importo_pratica(motivo_negativa="no_residui")[0] == Decimal("25.00")


def test_override_serve_il_motivo_e_vince_sulla_tariffa():
    try:
        fatt.override_valido(10, "", "perito")
    except ValueError:
        pass
    else:
        raise AssertionError("motivo obbligatorio")
    voce = fatt.override_valido(10, "pratica complessa", "perito")
    assert fatt.importo_pratica(override=voce) == (Decimal("10.00"), True)


def test_riepilogo_del_mese():
    r = fatt.riepilogo([
        {},
        {"motivo_negativa": "chiusura_senza_seguito"},
        {"override": {"importo": 40}},
    ])
    assert r["chiusi"] == 3 and r["senza_seguito"] == 1 and r["fuori_standard"] == 1
    assert r["fatturato"] == 25 + 5 + 40


def test_tariffe_per_studio():
    assert fatt.importo_pratica(impostazioni={"standard": "30"})[0] == Decimal("30.00")
