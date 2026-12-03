# ruff: noqa: F811
"""Passaggi di lavorazione, gate delle fasi, scarico, escalation scelta dal modello e chiusura automatica."""
import asyncio
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.domain.regia_passaggi import (
    blocchi,
    da_fare,
    imposta,
    inizializza,
    normalizza,
    tracciati,
)
from app.domain.regia_proattivita import DecisioneAtto, chiusura_automatica_ammessa, valida_escalation
from app.models.claim import Claim
from app.models.regia import ClaimAtto, ClaimEstimateRevision, ClaimQuestion, ClaimWorkflow, TenantClaimState
from app.models.tenant import Tenant
from app.services.regia_passaggi_service import PassaggiService
from app.services.regia_proattivita_service import ProattivitaService
from app.services.regia_service import RegiaError, RegiaService
from tests.test_regia_proattivita_flow import (  # noqa: F401  (fixture e helper condivisi)
    IBAN_OK,
    T,
    _atto,
    _calcolo,
    _classify_mail_as_atto,
    _doc,
    _jobs,
    _lease,
    _mail_with_attachment,
    _report,
    _rows,
    world,
)

QUANDO = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)


# --- regole pure ------------------------------------------------------------------------------


def test_a_claim_without_passages_is_not_gated():
    assert not tracciati(None) and not tracciati({})
    assert blocchi("stima", None) == [] and blocchi("chiusura", None) == [] and blocchi("invio_atto", None) == []


def test_estimate_needs_the_download_and_the_act_needs_an_estimate():
    passaggi = inizializza()
    assert tracciati(passaggi)
    assert len(blocchi("stima", passaggi)) == 2
    passaggi, _ = imposta(passaggi, "scheda_sf", "pronto", chi="estensione", quando=QUANDO)
    assert len(blocchi("stima", passaggi)) == 1
    passaggi, _ = imposta(passaggi, "download", "parziale", chi="estensione", quando=QUANDO)
    assert "parziale" in blocchi("stima", passaggi)[0]
    passaggi, _ = imposta(passaggi, "download", "pronto", chi="estensione", quando=QUANDO)
    assert blocchi("stima", passaggi) == []
    assert blocchi("invio_atto", passaggi, ha_stima=False) == ["Manca una stima salvata"]
    assert blocchi("invio_atto", passaggi, ha_stima=True) == []


def test_closing_needs_every_closing_step_done():
    passaggi = inizializza()
    for pid in ("reclaim", "perizia_sf", "pagina_sf", "caricamento", "documenti", "foto"):
        passaggi, _ = imposta(passaggi, pid, "pronto", chi="estensione", quando=QUANDO)
    assert blocchi("chiusura", passaggi) == ["Chiusura Salesforce: non compilato"]
    passaggi, _ = imposta(passaggi, "chiusura_sf", "pronto", chi="estensione", quando=QUANDO)
    assert blocchi("chiusura", passaggi) == []


def test_done_steps_are_skipped_partial_ones_completed():
    passaggi = inizializza()
    passaggi, _ = imposta(passaggi, "reclaim", "pronto", chi="estensione", quando=QUANDO)
    passaggi, _ = imposta(passaggi, "perizia_sf", "parziale", chi="estensione", quando=QUANDO)
    azioni = {voce["id"]: voce["azione"] for voce in da_fare(passaggi, ["reclaim", "perizia_sf", "pagina_sf"])}
    assert azioni == {"reclaim": "salta", "perizia_sf": "completa", "pagina_sf": "fai"}


def test_an_agent_never_downgrades_a_done_step_and_the_perito_choice_wins():
    passaggi = inizializza()
    passaggi, _ = imposta(passaggi, "reclaim", "pronto", chi="estensione", quando=QUANDO)
    passaggi, cambiato = imposta(passaggi, "reclaim", "in_compilazione", chi="estensione", quando=QUANDO)
    assert not cambiato and passaggi["reclaim"]["stato"] == "pronto"
    passaggi, cambiato = imposta(passaggi, "reclaim", "non_compilato", chi="perito", quando=QUANDO)
    assert cambiato and passaggi["reclaim"]["stato"] == "non_compilato"
    passaggi, _ = imposta(passaggi, "foto", "pronto", chi="perito", quando=QUANDO)
    passaggi, cambiato = imposta(passaggi, "foto", "errore", chi="agente", quando=QUANDO)
    assert not cambiato and passaggi["foto"]["stato"] == "pronto"


def test_unknown_values_are_normalised():
    voci = normalizza({"reclaim": {"stato": "boh"}, "xx": {"stato": "pronto"}})
    assert voci["reclaim"]["stato"] == "non_compilato" and "xx" not in voci


def test_automatic_closure_only_for_the_clean_case():
    pulita = DecisioneAtto(pronto=True, iban=IBAN_OK, beneficiario="Mario Rossi", controlli={"e_atto": True, "firmato": True})
    assert chiusura_automatica_ammessa(pulita, stima_approvata=True, questioni_aperte=0)[0] is True
    assert chiusura_automatica_ammessa(pulita, stima_approvata=False, questioni_aperte=0)[0] is False
    assert chiusura_automatica_ammessa(pulita, stima_approvata=True, questioni_aperte=1)[0] is False
    assert chiusura_automatica_ammessa(pulita, stima_approvata=True, questioni_aperte=0, avvisi=1)[0] is False
    dubbia = DecisioneAtto(pronto=False, questione="beneficiario_terzo", controlli={"e_atto": True, "firmato": True})
    assert chiusura_automatica_ammessa(dubbia, stima_approvata=True, questioni_aperte=0)[0] is False


def test_the_model_escalation_needs_a_written_reason():
    assert valida_escalation({"tipo": "Contestazione Stima", "motivo": "Il liquidatore contesta la stima di 540 euro"}) == {
        "tipo": "contestazione_stima",
        "motivo": "Il liquidatore contesta la stima di 540 euro",
    }
    assert valida_escalation({"tipo": "x", "motivo": "boh"}) is None
    assert valida_escalation("sì") is None and valida_escalation(None) is None


# --- sul database -----------------------------------------------------------------------------


async def _chiari(db):
    tenant = await db.get(Tenant, T)
    tenant.settings_json = {"workflow_profile": "chiari"}
    for code in ("ATTO_PRONTO", "DAL_PERITO", "DA_CHIUDERE", "CHIUSURA_DA_RIVEDERE", "CHIUSO"):
        db.add(TenantClaimState(id=f"s-{code}", tenant_id=T, code=code, label=code, is_meta=False, sort_order=1, active=True))


def test_a_new_claim_queues_the_download_for_the_extension_once(world):
    async def work(db):
        await _chiari(db)
        await db.flush()
        job = await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        again = await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        return job, again, await db.get(ClaimWorkflow, "c-1")

    job, again, workflow = asyncio.run(world.run(work))
    assert (job.job_type, job.resource, job.phase) == ("scarica_sinistro", "chrome", "nuovo_incarico")
    assert again is None  # idempotente
    assert tracciati(workflow.passages_json) and workflow.passages_json["download"]["stato"] == "non_compilato"


def test_studios_without_the_chiari_profile_get_no_download_job(world):
    job = asyncio.run(world.run(lambda db: PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")))
    assert job is None


def test_files_are_read_after_the_download_and_the_estimate_waits_for_the_whole_download(world):
    async def seed(db):
        await _chiari(db)
        db.add_all([_doc("pol"), _doc("fat")])
        await db.flush()
        await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        # L'estensione scarica: il lavoro di scarico chiude da solo (la coda unica di Chrome lo serve).
        job = (await _jobs(db, "scarica_sinistro"))[0]
        job.status = "completed"

    asyncio.run(world.run(seed))
    # Mentre lo scarico non ha prodotto nulla i file non si rincorrono.
    assert asyncio.run(world.run(lambda db: ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1"))) == []

    async def parziale(db):
        await PassaggiService.imposta(db, tenant_id=T, claim_id="c-1", passaggio="scheda_sf", stato="pronto", chi="estensione")
        await PassaggiService.imposta(db, tenant_id=T, claim_id="c-1", passaggio="download", stato="parziale", chi="estensione")
        job = await _lease(db)
        assert job.job_type == "classifica_documento"  # il download parziale basta per cominciare a leggere
        await _report(db, job, _rows(("pol", "polizza", 0.9), ("fat", "fattura", 0.9)))
        return await _jobs(db, "bozza_perizia"), (await db.get(ClaimWorkflow, "c-1")).passages_json

    drafts, passaggi = asyncio.run(world.run(parziale))
    assert drafts == []  # download parziale: niente stima
    assert passaggi["lettura"]["stato"] == "parziale"

    async def scaricato(db):
        result = await PassaggiService.imposta(db, tenant_id=T, claim_id="c-1", passaggio="download", stato="pronto", chi="estensione")
        return result, await _jobs(db, "bozza_perizia")

    result, drafts = asyncio.run(world.run(scaricato))
    assert len(drafts) == 1  # parte da sola appena lo scarico è completo
    assert result["avanzamento"]["attivita"].startswith("In coda: valuto la stima")
    assert result["avanzamento"]["pronti"] == 2


def test_a_complete_download_starts_the_reading_by_itself(world):
    async def work(db):
        await _chiari(db)
        db.add(_doc("d1"))
        await db.flush()
        await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        (await _jobs(db, "scarica_sinistro"))[0].status = "completed"
        await PassaggiService.imposta(db, tenant_id=T, claim_id="c-1", passaggio="scheda_sf", stato="pronto", chi="estensione")
        await PassaggiService.imposta(db, tenant_id=T, claim_id="c-1", passaggio="download", stato="pronto", chi="estensione")
        return [j.job_type for j in await _jobs(db) if j.status == "pending"]

    assert asyncio.run(world.run(work)) == ["classifica_documento"]


def test_a_perito_cannot_queue_a_draft_before_the_download_is_complete(world):
    async def work(db):
        await _chiari(db)
        await db.flush()
        await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        job = (await _jobs(db, "scarica_sinistro"))[0]
        job.status = "completed"
        await db.flush()
        with pytest.raises(RegiaError, match="Scheda SF"):
            await RegiaService.enqueue_job(
                db, tenant_id=T, claim_id="c-1", job_type="bozza_perizia", phase="nuovo_incarico",
                resource="modello_locale", created_by_user_id=None,
            )

    asyncio.run(world.run(work))


def test_an_agent_cannot_register_a_claim_as_closed_without_the_closing_steps(world):
    async def work(db):
        await _chiari(db)
        await db.flush()
        await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        job = (await _jobs(db, "scarica_sinistro"))[0]
        with pytest.raises(RegiaError, match="Non ancora possibile"):
            await RegiaService.set_state(db, tenant_id=T, claim_id="c-1", code="CHIUSO", source="agente", job_id=job.id)
        # Il perito resta padrone: può chiudere a mano.
        claim = await RegiaService.set_state(db, tenant_id=T, claim_id="c-1", code="CHIUSO", source="perito")
        return claim.closed_at

    assert asyncio.run(world.run(work)) is not None


def test_a_mail_escalated_by_the_model_opens_a_question(world):
    _mail_with_attachment(world, subject="Contestazione della stima")

    async def work(db):
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        job = await _lease(db)
        done = await _report(
            db, job,
            {"classe": "contestazione", "escalare": {"tipo": "contestazione_stima", "motivo": "Il liquidatore contesta la stima e chiede un incontro"}},
        )
        return done, list((await db.execute(select(ClaimQuestion))).scalars().all())

    done, questions = asyncio.run(world.run(work))
    assert done.status == "completed"
    assert [q.question_type for q in questions] == ["mail_contestazione_stima"]
    assert done.result_json["escalazione"]["questione_id"] == questions[0].id


def test_a_mail_the_model_cannot_classify_is_flagged_and_opens_no_question(world):
    _mail_with_attachment(world)

    async def work(db):
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        for _ in range(3):
            job = await _lease(db)
            await _report(db, job, {}, ok=False, error="risposta non valida")
        return (await _jobs(db, "classifica_mail"))[0], list((await db.execute(select(ClaimQuestion))).scalars().all())

    job, questions = asyncio.run(world.run(work))
    assert job.status == "failed" and job.outcome == "non_classificata"
    assert questions == []


def _signed_act_job(world, *, approved: bool, open_question: bool = False):
    _mail_with_attachment(world)

    async def seed(db):
        await _chiari(db)
        if approved:
            await RegiaService.save_revision(
                db, tenant_id=T, claim_id="c-1", revision_number=1, input_json={}, calculation_json=_calcolo("1200.00")
            )
            revision = (await db.execute(select(ClaimEstimateRevision))).scalar_one()
            revision.approved_at = QUANDO
        if open_question:
            await RegiaService.open_question(
                db, tenant_id=T, claim_id="c-1", job_id=None, question_type="altro", description="Da vedere"
            )

    asyncio.run(world.run(seed))
    _classify_mail_as_atto(world)

    async def work(db):
        job = await _lease(db)
        assert job.job_type == "verifica_atto_firmato"
        done = await _report(db, job, _atto())
        return done, (await db.get(Claim, "c-1")), (await db.get(ClaimWorkflow, "c-1")), list(
            (await db.execute(select(ClaimAtto))).scalars().all()
        )

    return asyncio.run(world.run(work))


def test_a_clean_agreed_closure_registers_the_iban_by_itself(world):
    job, claim, workflow, atti = _signed_act_job(world, approved=True)
    assert job.result_json["chiusura_automatica"]["eseguita"] is True
    assert job.outcome == "ok"
    assert [(a.kind, a.iban, a.iban_verified) for a in atti] == [("firmato", IBAN_OK, True)]
    assert workflow.tenant_state_code == "DA_CHIUDERE" and claim.closed_at is None  # chiude l'estensione, non l'agente


def test_a_closure_with_an_unapproved_estimate_stays_a_proposal(world):
    job, _claim, workflow, atti = _signed_act_job(world, approved=False)
    assert job.result_json["chiusura_automatica"]["eseguita"] is False
    assert job.outcome == "CHIUSURA_DA_RIVEDERE" and atti == []
    assert workflow.tenant_state_code == "CHIUSURA_DA_RIVEDERE"


def test_a_closure_with_an_open_question_stays_a_proposal(world):
    job, _claim, _workflow, atti = _signed_act_job(world, approved=True, open_question=True)
    assert job.result_json["chiusura_automatica"]["eseguita"] is False and atti == []
    assert job.outcome == "CHIUSURA_DA_RIVEDERE"


def test_the_progress_names_what_the_agent_is_doing(world):
    async def work(db):
        await _chiari(db)
        db.add(_doc("d1"))
        await db.flush()
        await PassaggiService.avvia_scarico(db, tenant_id=T, claim_id="c-1")
        job = (await _jobs(db, "scarica_sinistro"))[0]
        in_coda = await PassaggiService.leggi(db, tenant_id=T, claim_id="c-1")
        job.status = "processing"
        in_corso = await PassaggiService.leggi(db, tenant_id=T, claim_id="c-1")
        return in_coda, in_corso

    in_coda, in_corso = asyncio.run(world.run(work))
    assert in_coda["avanzamento"]["attivita"] == "In coda: scarico documenti e foto dal sinistro"
    assert in_corso["avanzamento"]["attivita"] == "Scarico documenti e foto dal sinistro"
    assert in_corso["avanzamento"]["in_corso"] is True
    assert in_corso["tracciata"] is True
