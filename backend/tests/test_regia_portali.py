# ruff: noqa: F811
"""Sessioni di Salesforce e ReClaim, pausa e modalità della coda: una chiusura senza ReClaim aspetta e avvisa."""
import asyncio

import pytest

from app.domain import regia_portali as portali_dom
from app.domain.regia_portali import mancanti, registra, richiesti, segue_ammette
from app.services import push_notifier
from app.services.regia_portali_service import PortaliService
from app.services.regia_service import RegiaError, RegiaService
from tests.test_regia_proattivita_flow import T, _jobs, _report, world  # noqa: F401


def test_closure_needs_reclaim_other_jobs_only_salesforce():
    assert richiesti("scarica_sinistro", "nuovo_incarico") == ("salesforce",)
    assert richiesti("compila_portale", "chiusura") == ("salesforce", "reclaim")
    assert richiesti("compila_portale", "nuovo_incarico", {"tipo": "chiusura"}) == ("salesforce", "reclaim")
    assert richiesti("classifica_mail", "posta") == ()


def test_the_perito_confirmation_survives_an_absent_report_but_not_an_expired_one():
    stato, _ = registra(None, "reclaim", "conferma", fonte="perito")
    assert stato["reclaim"]["attiva"] is True
    stato, _ = registra(stato, "reclaim", "assente", fonte="estensione")
    assert stato["reclaim"]["attiva"] is True
    stato, _ = registra(stato, "reclaim", "scaduta", fonte="estensione")
    assert stato["reclaim"]["attiva"] is False
    # Confermato a mano ma non ancora visto dall'estensione: l'estensione che non lo vede non lo spegne né lo accende.
    stato, _ = registra(None, "salesforce", "attiva", fonte="estensione")
    assert mancanti(("salesforce", "reclaim"), stato) == ["reclaim"]
    with pytest.raises(ValueError):
        registra(None, "vittoria", "attiva", fonte="estensione")


def test_session_errors_and_queue_modes():
    assert portali_dom.testo_di_sessione("La scheda ReClaim chiede il login") == "reclaim"
    assert portali_dom.testo_di_sessione("sessione scaduta su login.salesforce.com") == "salesforce"
    assert portali_dom.testo_di_sessione("timeout") is None
    assert segue_ammette("chiusure", "chiusura") and not segue_ammette("chiusure", "nuovo_incarico")
    assert segue_ammette("aperture", "nuovo_incarico") and not segue_ammette("aperture", "chiusura")
    assert segue_ammette("entrambe", "chiusura")


async def _chrome_job(db, phase="chiusura", job_type="compila_portale", claim="c-1"):
    return await RegiaService.enqueue_job(
        db, tenant_id=T, claim_id=claim, job_type=job_type, phase=phase, resource="chrome", created_by_user_id=None,
        input_json={"tipo": "chiusura"} if phase == "chiusura" else {},
    )


async def _lease_chrome(db):
    return await RegiaService.lease_next(db, tenant_id=T, worker_id="ext-1", supported_resources=["chrome"])


@pytest.fixture
def avvisi(monkeypatch):
    inviati = []

    async def finto(db, user_ids, *, title, body, data=None, thread_id=None):
        inviati.append((title, body, data))
        return 1

    monkeypatch.setattr(push_notifier, "notify_alert", finto)
    return inviati


def test_a_closure_waits_for_reclaim_and_the_perito_is_notified_once(world, avvisi):
    async def work(db):
        await _chrome_job(db)
        await PortaliService.registra(db, tenant_id=T, nome="salesforce", stato="attiva", fonte="estensione")
        primo = await _lease_chrome(db)
        secondo = await _lease_chrome(db)
        vista = await PortaliService.leggi(db, tenant_id=T)
        return primo, secondo, vista

    primo, secondo, vista = asyncio.run(world.run(work))
    assert primo is None and secondo is None
    assert vista["serve_login"] == ["reclaim"]
    assert vista["coda"]["ostacolo"]["portali"] == ["reclaim"] and "ReClaim" in vista["coda"]["ostacolo"]["nota"]
    assert vista["coda"]["ostacolo"]["rif"] == "SX-0001"
    assert len(avvisi) == 1 and avvisi[0][0] == "Serve il login su ReClaim"  # una volta sola, non a ogni giro


def test_the_closure_starts_by_itself_when_reclaim_is_back(world, avvisi):
    async def work(db):
        await _chrome_job(db)
        await PortaliService.registra(db, tenant_id=T, nome="salesforce", stato="attiva", fonte="estensione")
        assert await _lease_chrome(db) is None
        vista = await PortaliService.registra(db, tenant_id=T, nome="reclaim", stato="attiva", fonte="estensione")
        job = await _lease_chrome(db)
        return vista, job

    vista, job = asyncio.run(world.run(work))
    assert vista["coda"]["ostacolo"] is None  # l'avviso sparisce da solo
    assert job is not None and job.job_type == "compila_portale"


def test_opening_work_does_not_need_reclaim(world, avvisi):
    async def work(db):
        await _chrome_job(db, phase="nuovo_incarico", job_type="scarica_sinistro")
        await PortaliService.registra(db, tenant_id=T, nome="salesforce", stato="attiva", fonte="estensione")
        return await _lease_chrome(db)

    assert asyncio.run(world.run(work)) is not None and avvisi == []


def test_without_salesforce_nothing_starts_and_the_perito_is_told(world, avvisi):
    async def work(db):
        await _chrome_job(db, phase="nuovo_incarico", job_type="scarica_sinistro")
        return await _lease_chrome(db), await PortaliService.leggi(db, tenant_id=T)

    job, vista = asyncio.run(world.run(work))
    assert job is None and vista["serve_login"] == ["salesforce", "reclaim"]
    assert "Salesforce" in vista["coda"]["ostacolo"]["nota"] and len(avvisi) == 1


def test_pause_and_mode_hold_chrome_jobs_back(world, avvisi):
    async def work(db):
        await PortaliService.registra(db, tenant_id=T, nome="salesforce", stato="attiva", fonte="estensione")
        await _chrome_job(db, phase="nuovo_incarico", job_type="scarica_sinistro")
        await PortaliService.comando_coda(db, tenant_id=T, comando="sospendi")
        sospesa = await _lease_chrome(db)
        await PortaliService.comando_coda(db, tenant_id=T, comando="riprendi")
        await PortaliService.comando_coda(db, tenant_id=T, comando="segue", valore="chiusure")
        solo_chiusure = await _lease_chrome(db)
        await PortaliService.comando_coda(db, tenant_id=T, comando="segue", valore="entrambe")
        via = await _lease_chrome(db)
        with pytest.raises(RegiaError):
            await PortaliService.comando_coda(db, tenant_id=T, comando="segue", valore="boh")
        return sospesa, solo_chiusure, via

    sospesa, solo_chiusure, via = asyncio.run(world.run(work))
    assert sospesa is None and solo_chiusure is None and via is not None
    assert avvisi == []  # pausa e modalità sono scelte del perito, non un avviso


def test_a_session_that_expires_mid_job_puts_the_job_back_without_a_failed_attempt(world, avvisi):
    async def work(db):
        await PortaliService.registra(db, tenant_id=T, nome="salesforce", stato="attiva", fonte="estensione")
        await PortaliService.registra(db, tenant_id=T, nome="reclaim", stato="attiva", fonte="estensione")
        await _chrome_job(db)
        job = await _lease_chrome(db)
        done = await RegiaService.report_esito(
            db, tenant_id=T, job_id=job.id, worker_id="ext-1", ok=False, output=None, model_level=None,
            duration_ms=5, cost_amount=None, error="La scheda ReClaim chiede il login", rinviato=False,
        )
        return done, await PortaliService.leggi(db, tenant_id=T)

    done, vista = asyncio.run(world.run(work))
    assert done.status == "pending" and done.retry_count == 0  # non conta come tentativo
    assert vista["portali"]["reclaim"]["attiva"] is False and vista["serve_login"] == ["reclaim"]
    assert len(avvisi) == 1


def test_a_studio_without_the_block_reads_both_portals_as_not_connected(world):
    vista = asyncio.run(world.run(lambda db: PortaliService.leggi(db, tenant_id=T)))
    assert vista["serve_login"] == ["salesforce", "reclaim"] and vista["coda"]["segue"] == "entrambe"
