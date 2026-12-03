"""Proattività locale da capo a capo sul backend: pianificazione, esiti e stati, con dati di fantasia."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

import app.models  # noqa: F401  (registra ogni tabella)
from app.core.database import Base
from app.models.attachment import Attachment
from app.models.claim import Claim
from app.models.document import Document
from app.models.email import Email, EmailClaimLink, Mailbox
from app.models.process_job import ProcessJob
from app.models.regia import ClaimAtto, ClaimEstimateRevision, ClaimGroup, ClaimGroupMember, ClaimQuestion, ClaimWorkflow, TenantClaimState
from app.models.tenant import Tenant
from app.models.user import User
from app.services.regia_proattivita_service import ProattivitaService
from app.services.regia_service import RegiaError, RegiaService


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


IBAN_OK = "IT60X0542811101000000123456"
IBAN_ALTRO = "GB82WEST12345698765432"
T = "t-1"
NOW = datetime.now(timezone.utc)
TABLES = [
    Tenant, User, Claim, Document, Email, EmailClaimLink, Mailbox, Attachment, ProcessJob,
    ClaimEstimateRevision, ClaimQuestion, ClaimWorkflow, ClaimAtto, ClaimGroup, ClaimGroupMember, TenantClaimState,
]


class World:
    def __init__(self, tmp_path):
        self.engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/{uuid.uuid4().hex}.db")
        self.factory = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def setup(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=[m.__table__ for m in TABLES]))
        async with self.factory() as db:
            db.add(Tenant(id=T, name="Studio di prova", slug="prova"))
            db.add(Claim(
                id="c-1", tenant_id=T, external_ref="SX-0001", stato_corrente="da_gestire_tradizionale",
                stato_substati=[], nome_contraente="Mario Rossi", nome_assicurato="Mario Rossi",
            ))
            db.add(Claim(
                id="c-2", tenant_id=T, external_ref="SX-0002", stato_corrente="da_gestire_tradizionale", stato_substati=[],
            ))
            await db.commit()

    async def run(self, work):
        async with self.factory() as db:
            result = await work(db)
            await db.commit()
            return result

    async def close(self):
        await self.engine.dispose()


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    asyncio.run(w.setup())
    yield w
    asyncio.run(w.close())


def _doc(doc_id, claim="c-1", name=None, mime="application/pdf", **extra):
    fields = {"uploaded_at": NOW - timedelta(hours=1), **extra}
    return Document(
        id=doc_id, tenant_id=T, claim_id=claim, file_name=name or f"{doc_id}.pdf", mime_type=mime, size_bytes=1000,
        storage_path=f"{claim}/{doc_id}.pdf", status="active", **fields,
    )


def _email(email_id, subject="Atto firmato", received=None, sender="assicurato@example.org"):
    return Email(
        id=email_id, tenant_id=T, message_id=f"gmail:{email_id}", from_address=sender, subject=subject,
        body_text="In allegato l'atto firmato.", received_at=received or NOW - timedelta(hours=2),
    )


def _link(email_id, claim="c-1"):
    return EmailClaimLink(id=f"l-{email_id}-{claim}", tenant_id=T, email_id=email_id, claim_id=claim, link_type="primary", created_by="auto")


async def _lease(db, worker="mac-1"):
    return await RegiaService.lease_next(db, tenant_id=T, worker_id=worker, mac_idle=True, supported_model_levels=["L0", "L1"])


async def _report(db, job, output, *, ok=True, worker="mac-1", error=None):
    return await RegiaService.report_esito(
        db, tenant_id=T, job_id=job.id, worker_id=worker, ok=ok, output=output, model_level="L1",
        duration_ms=10, cost_amount=None, error=error, rinviato=False,
    )


async def _jobs(db, job_type=None):
    query = select(ProcessJob).order_by(ProcessJob.created_at.asc(), ProcessJob.id.asc())
    if job_type:
        query = query.where(ProcessJob.job_type == job_type)
    return list((await db.execute(query)).scalars().all())


def _rows(*pairs):
    return {"classificazioni": [
        {"document_id": d, "tag": tag, "confidenza": conf, "fonte": "testo", "pagina": 1, "motivo": "prova"} for d, tag, conf in pairs
    ]}


# --- A: file ----------------------------------------------------------------------------------


def test_new_files_are_planned_once_and_classified(world):
    async def seed(db):
        db.add_all([_doc("d1"), _doc("d2"), _doc("d3", claim="c-2")])
        db.add(_doc("old", name="vecchio.pdf", uploaded_at=NOW - timedelta(days=90)))
        db.add(_doc("zip", name="archivio.zip", mime="application/zip"))

    asyncio.run(world.run(seed))
    created = asyncio.run(world.run(lambda db: ProattivitaService.plan_work(db, tenant_id=T)))
    assert sorted((j.claim_id, j.job_type) for j in created) == [("c-1", "classifica_documento"), ("c-2", "classifica_documento")]
    one = next(j for j in created if j.claim_id == "c-1")
    assert sorted(one.input_json["document_ids"]) == ["d1", "d2"]  # niente archivio vecchio, né zip
    assert (one.phase, one.resource, one.model_level) == ("documenti", "modello_locale", "L1")
    # Il vocabolario arriva con il lavoro: il worker Swift non ne tiene una copia.
    assert "fattura" in one.input_json["tag_ammessi"] and "foto_bene" in one.input_json["tag_ammessi"]
    # Pianificare di nuovo non crea doppioni: c'è già un lavoro aperto per pratica.
    assert asyncio.run(world.run(lambda db: ProattivitaService.plan_work(db, tenant_id=T))) == []


def test_the_worker_tags_files_and_only_confident_tags_are_applied(world):
    async def seed(db):
        db.add_all([_doc("d1", tags_json=["manuale"]), _doc("d2"), _doc("d3")])
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")

    asyncio.run(world.run(seed))

    async def work(db):
        job = await _lease(db)
        assert job.job_type == "classifica_documento"
        output = _rows(("d1", "polizza", 0.95), ("d2", "fattura", 0.4), ("estraneo", "fattura", 0.99))
        return await _report(db, job, output)

    job = asyncio.run(world.run(work))
    assert job.status == "completed" and job.outcome == "ok"
    assert job.result_json["applicati"] == 1 and job.result_json["da_verificare"] == 1
    assert job.result_json["non_classificati"] == ["d3"]

    async def read(db):
        return {d.id: d for d in (await db.execute(select(Document))).scalars().all()}

    docs = asyncio.run(world.run(read))
    assert docs["d1"].tags_json == ["manuale", "polizza"] and docs["d1"].category == "polizza"
    assert docs["d1"].metadata_json["regia"]["tag"] == "polizza" and docs["d1"].metadata_json["regia"]["applicato"] is True
    assert docs["d1"].metadata_json["regia"]["livello"] == "L1"
    assert docs["d2"].tags_json is None and docs["d2"].category is None  # sotto soglia: solo suggerimento
    assert docs["d2"].metadata_json["regia"]["applicato"] is False
    assert docs["d3"].metadata_json is None


def test_a_claim_state_is_not_touched_by_file_classification_even_when_it_fails(world):
    async def seed(db):
        db.add(_doc("d1"))
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")

    asyncio.run(world.run(seed))
    for _ in range(3):
        async def fail(db):
            job = await _lease(db)
            await _report(db, job, {}, ok=False, error="risposta del modello non valida")

        asyncio.run(world.run(fail))

    async def read(db):
        return (await _jobs(db))[0], await db.get(Claim, "c-1"), (await db.execute(select(ClaimQuestion))).scalars().all()

    job, claim, questions = asyncio.run(world.run(read))
    assert job.status == "failed" and job.retry_count == 3 and job.model_level == "L1"  # nessun salto a L2/L3
    assert [q.question_type for q in questions] == ["tentativi_esauriti"]
    assert claim.stato_corrente == "da_gestire_tradizionale"  # i file non cambiano lo stato


def test_classified_policy_and_invoice_open_the_draft_job(world):
    async def seed(db):
        db.add_all([_doc("pol"), _doc("fat"), _doc("foto", name="foto.jpg", mime="image/jpeg")])
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")

    asyncio.run(world.run(seed))

    async def classify(db):
        job = await _lease(db)
        await _report(db, job, _rows(("pol", "polizza", 0.9), ("fat", "fattura", 0.9), ("foto", "foto_bene", 0.8)))
        return await _jobs(db, "bozza_perizia")

    drafts = asyncio.run(world.run(classify))
    assert len(drafts) == 1
    draft = drafts[0]
    assert sorted(draft.input_json["document_ids"]) == ["fat", "pol"] and draft.phase == "nuovo_incarico"
    assert "danno_immateriale" in draft.input_json["categorie_voce"]
    assert asyncio.run(world.run(lambda db: ProattivitaService.plan_work(db, tenant_id=T))) == []


def test_without_the_policy_no_draft_is_planned(world):
    async def seed(db):
        db.add_all([_doc("fat"), _doc("den")])
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        job = await _lease(db)
        await _report(db, job, _rows(("fat", "fattura", 0.9), ("den", "denuncia", 0.9)))

    asyncio.run(world.run(seed))
    assert asyncio.run(world.run(lambda db: _jobs(db, "bozza_perizia"))) == []


# --- C: bozza di perizia ----------------------------------------------------------------------


def _ready_for_draft(world):
    async def seed(db):
        db.add_all([_doc("pol"), _doc("fat")])
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        job = await _lease(db)
        await _report(db, job, _rows(("pol", "polizza", 0.9), ("fat", "fattura", 0.9)))

    asyncio.run(world.run(seed))


def _calcolo(liquidabile):
    return {"totali": {"liquidabile": liquidabile}, "hash_calcolo": "h"}


def test_the_draft_must_match_a_saved_revision_and_leaves_the_state_to_the_perito(world):
    _ready_for_draft(world)

    async def work(db):
        job = await _lease(db)
        assert job.job_type == "bozza_perizia"
        revision = await RegiaService.save_revision(
            db, tenant_id=T, claim_id="c-1", revision_number=1, input_json={"beni": []}, calculation_json=_calcolo("540.50")
        )
        done = await _report(db, job, {"revision_number": 1, "liquidabile": "540.50", "voci": 4, "voci_escluse": 1, "fonti": ["fat p.1"]})
        return done, revision, await db.get(Claim, "c-1"), await db.get(ClaimWorkflow, "c-1")

    job, revision, claim, workflow = asyncio.run(world.run(work))
    assert job.status == "completed" and job.outcome == "ATTO_PRONTO"
    assert job.result_json["revision_id"] == revision.id and job.result_json["da_approvare"] is True
    assert revision.approved_at is None  # l'agente non approva mai
    assert workflow.tenant_state_code == "ATTO_PRONTO"
    assert claim.stato_corrente != "da_gestire_tradizionale"


def test_a_draft_that_does_not_match_the_saved_revision_is_a_failed_attempt(world):
    _ready_for_draft(world)

    async def work(db):
        job = await _lease(db)
        missing = await _report(db, job, {"revision_number": 1, "liquidabile": "100.00"})
        first = (missing.status, missing.retry_count, missing.last_error)
        await RegiaService.save_revision(
            db, tenant_id=T, claim_id="c-1", revision_number=1, input_json={}, calculation_json=_calcolo("540.50")
        )
        job = await _lease(db)
        wrong = await _report(db, job, {"revision_number": 1, "liquidabile": "999.00"})
        return first, (wrong.retry_count, wrong.last_error)

    first, second = asyncio.run(world.run(work))
    assert first[0] == "pending" and first[1] == 1 and "non è stata salvata" in first[2]
    assert second[0] == 2 and "non coincide" in second[1]


def test_a_partial_draft_creates_no_revision_and_leaves_the_state_alone(world):
    _ready_for_draft(world)

    async def work(db):
        job = await _lease(db)
        done = await _report(
            db,
            job,
            {"parziale": True, "mancanti": ["massimale della garanzia non letto"], "partite": [], "avvisi": ["polizza illeggibile"]},
        )
        revisions = await RegiaService.list_revisions(db, T, "c-1")
        return done, revisions, await db.get(ClaimWorkflow, "c-1")

    job, revisions, workflow = asyncio.run(world.run(work))
    assert job.status == "completed" and job.outcome == "ok" and revisions == []
    assert job.result_json["parziale"] is True and job.result_json["mancanti"] == ["massimale della garanzia non letto"]
    assert workflow is None or workflow.tenant_state_code != "DAL_PERITO"


def test_a_partial_draft_must_say_what_is_missing(world):
    _ready_for_draft(world)

    async def work(db):
        job = await _lease(db)
        return await _report(db, job, {"parziale": True, "mancanti": []})

    job = asyncio.run(world.run(work))
    assert job.status == "pending" and job.retry_count == 1


def test_the_agent_cannot_save_a_lower_amount_than_already_proposed(world):
    async def work(db):
        db.add(ClaimAtto(id="a-1", tenant_id=T, claim_id="c-1", kind="inviato", amount=Decimal("1000.00")))
        await db.flush()
        with pytest.raises(RegiaError):
            await RegiaService.save_revision(
                db, tenant_id=T, claim_id="c-1", revision_number=1, input_json={}, calculation_json=_calcolo("900.00")
            )

    asyncio.run(world.run(work))


# --- B: atto firmato e IBAN -------------------------------------------------------------------


def _mail_with_attachment(world, *, subject="Atto firmato"):
    async def seed(db):
        db.add(_email("m1", subject))
        db.add(_link("m1"))
        db.add(Attachment(
            id="att-1", tenant_id=T, email_id="m1", claim_id="c-1", file_name="atto.pdf", mime_type="application/pdf",
            size_bytes=2000, storage_bucket="b", storage_path="m1/atto.pdf",
        ))
        db.add(Mailbox(id="mb", tenant_id=T, label="x", provider="gmail", email_address="studio@example.org", auth_type="oauth"))
        db.add(_email("own", "Re: Atto", sender="studio@example.org"))
        db.add(_link("own"))

    asyncio.run(world.run(seed))


def _classify_mail_as_atto(world):
    async def work(db):
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        job = await _lease(db)
        assert job.job_type == "classifica_mail"
        assert job.input_json["email_id"] == "m1" and job.input_json["allegati"] == ["atto.pdf"]
        await _report(db, job, {"classe": "atto_firmato"})
        return await _jobs(db)

    return asyncio.run(world.run(work))


def test_mails_of_the_studio_itself_are_not_classified_and_a_signed_act_chains_a_verification(world):
    _mail_with_attachment(world)
    jobs = _classify_mail_as_atto(world)
    assert sorted(j.job_type for j in jobs) == ["classifica_mail", "verifica_atto_firmato"]
    verify = next(j for j in jobs if j.job_type == "verifica_atto_firmato")
    assert verify.input_json == {"email_id": "m1"} and verify.phase == "chiusura" and verify.status == "pending"
    # Né la mail dello studio né la stessa mail vengono ripianificate.
    assert asyncio.run(world.run(lambda db: ProattivitaService.plan_work(db, tenant_id=T))) == []


def _verify(world, output):
    _mail_with_attachment(world)
    _classify_mail_as_atto(world)

    async def work(db):
        job = await _lease(db)
        assert job.job_type == "verifica_atto_firmato"
        done = await _report(db, job, output)
        claim = await db.get(Claim, "c-1")
        workflow = await db.get(ClaimWorkflow, "c-1")
        questions = list((await db.execute(select(ClaimQuestion))).scalars().all())
        atti = list((await db.execute(select(ClaimAtto))).scalars().all())
        return done, claim, workflow, questions, atti

    return asyncio.run(world.run(work))


def _atto(**extra):
    base = {"e_atto": True, "firmato": True, "iban": IBAN_OK, "intestatario": "Mario Rossi", "importo": "1.200,00", "documento_id": "att-1"}
    return {**base, **extra}


def test_a_signed_act_prepares_the_closure_but_never_closes_or_registers(world):
    job, claim, workflow, questions, atti = _verify(world, _atto())
    assert job.status == "completed" and job.outcome == "CHIUSURA_DA_RIVEDERE"
    assert job.result_json["decisione"]["pronto"] is True and job.result_json["decisione"]["iban"] == IBAN_OK
    assert workflow.tenant_state_code == "CHIUSURA_DA_RIVEDERE" and workflow.manual_state_code is None
    assert claim.closed_at is None and claim.stato_corrente != "chiuso"
    assert questions == [] and atti == []  # l'IBAN lo registra il perito, non l'agente


def test_a_third_party_iban_opens_a_question_and_still_flags_the_closure_for_review(world):
    job, _claim, workflow, questions, atti = _verify(world, _atto(intestatario="Luigi Bianchi"))
    assert job.result_json["decisione"]["pronto"] is False
    assert [q.question_type for q in questions] == ["beneficiario_terzo"] and questions[0].status == "aperta"
    assert workflow.tenant_state_code == "CHIUSURA_DA_RIVEDERE" and atti == []


def test_the_workers_notices_reach_the_perito_in_the_question(world):
    job, _claim, _workflow, questions, _atti = _verify(
        world,
        _atto(iban=None, avvisi=["Gli allegati riportano IBAN diversi: IT00AAA, IT00BBB"], firma={"digitale": False, "inchiostro": 0.01}),
    )
    assert [q.question_type for q in questions] == ["iban_non_valido"]
    assert "IBAN diversi" in questions[0].description
    assert questions[0].evidence_json["avvisi"] == ["Gli allegati riportano IBAN diversi: IT00AAA, IT00BBB"]
    assert job.result_json["firma"]["inchiostro"] == 0.01 and job.result_json["avvisi"]


def test_an_attachment_that_is_not_a_signed_act_leaves_the_state_alone(world):
    job, claim, workflow, questions, _atti = _verify(world, _atto(firmato=False))
    assert job.status == "completed" and job.outcome == "ok"
    assert [q.question_type for q in questions] == ["atto_non_firmato"]
    assert (workflow is None or workflow.tenant_state_code is None) and claim.stato_corrente == "da_gestire_tradizionale"


def test_an_unusable_reading_is_a_failed_attempt_not_a_decision(world):
    job, _claim, workflow, questions, _atti = _verify(world, {"firmato": True})
    assert job.status == "pending" and job.retry_count == 1 and questions == [] and workflow is None


def test_the_perito_confirms_the_proposal_and_only_once(world):
    _verify(world, _atto())

    async def work(db):
        before = await ProattivitaService.closure_status(db, tenant_id=T, claim_id="c-1")
        atto, question = await ProattivitaService.confirm_closure(db, tenant_id=T, claim_id="c-1")
        after = await ProattivitaService.closure_status(db, tenant_id=T, claim_id="c-1")
        with pytest.raises(RegiaError):
            await ProattivitaService.confirm_closure(db, tenant_id=T, claim_id="c-1")
        return before, atto, question, after

    before, atto, question, after = asyncio.run(world.run(work))
    assert before["pronta"] and not before["registrata"]
    assert question is None and atto.iban == IBAN_OK and atto.iban_verified is True and atto.amount == Decimal("1200.00")
    assert after["registrata"] and after["atto_id"] == atto.id


def test_nothing_can_be_confirmed_when_the_agent_asked_a_question(world):
    _verify(world, _atto(iban=IBAN_ALTRO))  # nessun IBAN precedente: ma l'intestatario coincide, quindi pronto

    async def work(db):
        # un secondo atto con un IBAN diverso dal registrato: cambio_iban
        await ProattivitaService.confirm_closure(db, tenant_id=T, claim_id="c-1")
        db.add(_email("m2", "Nuovo atto firmato"))
        db.add(_link("m2"))
        await db.flush()
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        job = await _lease(db)
        await _report(db, job, {"classe": "atto_firmato"})
        job = await _lease(db)
        done = await _report(db, job, _atto(iban=IBAN_OK))
        return done, await ProattivitaService.closure_status(db, tenant_id=T, claim_id="c-1")

    done, status = asyncio.run(world.run(work))
    assert done.result_json["decisione"]["questione"] == "cambio_iban" and status["pronta"] is False
    with pytest.raises(RegiaError):
        asyncio.run(world.run(lambda db: ProattivitaService.confirm_closure(db, tenant_id=T, claim_id="c-1")))


# --- materiali per il worker ------------------------------------------------------------------


def test_the_worker_sees_only_the_materials_of_its_own_job(world, monkeypatch):
    from app.services.vault_storage_service import VaultStorageService

    async def served(path):
        return b"%PDF-finto"

    monkeypatch.setattr(VaultStorageService, "download_bytes", staticmethod(served))

    async def work(db):
        db.add_all([_doc("d1"), _doc("d2", claim="c-2")])
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        planned = (await _jobs(db))[0]
        planned.input_json = {"document_ids": ["d1", "d2"]}  # d2 è di un'altra pratica
        job = await _lease(db)
        materials = await ProattivitaService.job_materials(db, tenant_id=T, job_id=job.id, worker_id="mac-1")

        async def download(item, worker="mac-1"):
            return await ProattivitaService.material_bytes(
                db, tenant_id=T, job_id=job.id, worker_id=worker, kind="documento", item_id=item
            )

        got = await download("d1")
        refused = []
        for call in (lambda: download("d2"), lambda: download("d1", "altro-mac")):
            with pytest.raises(RegiaError) as error:
                await call()
            refused.append(str(error.value))
        with pytest.raises(RegiaError):
            await ProattivitaService.job_materials(db, tenant_id=T, job_id=job.id, worker_id="altro-mac")
        return materials, got, refused

    materials, got, refused = asyncio.run(world.run(work))
    assert [item["id"] for item in materials["items"]] == ["d1"]
    assert materials["claim"]["id"] == "c-1" and materials["claim"]["nome_assicurato"] == "Mario Rossi"
    assert got == (b"%PDF-finto", "d1.pdf", "application/pdf")
    assert refused[0] == "Materiale non trovato per questo lavoro"


def test_a_closed_claim_is_not_reworked_but_its_mail_is_still_read(world):
    """Atto firmato tardivo: niente verifica né riepilogo. Le mail restano da leggere (chiarimenti dopo la chiusura)."""
    async def seed(db):
        claim = await db.get(Claim, "c-1")
        claim.closed_at = NOW
        db.add(_doc("d1"))
        db.add(_email("m1"))
        db.add(_link("m1"))

    asyncio.run(world.run(seed))
    created = asyncio.run(world.run(lambda db: ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")))
    assert [j.job_type for j in created] == ["classifica_mail"]  # niente file: la pratica è chiusa

    async def classify(db):
        job = await _lease(db)
        await _report(db, job, {"classe": "atto_firmato"})
        return await _jobs(db)

    jobs = asyncio.run(world.run(classify))
    assert [j.job_type for j in jobs] == ["classifica_mail"]  # l'atto su pratica chiusa non si verifica


def test_a_claim_waiting_for_the_inspection_gets_no_draft(world):
    async def seed(db):
        db.add(ClaimWorkflow(claim_id="c-1", tenant_id=T, tenant_state_code="ATTESA_SOPRALLUOGO"))
        db.add_all([_doc("pol"), _doc("fat")])
        await db.flush()
        await ProattivitaService.plan_work(db, tenant_id=T, claim_id="c-1")
        job = await _lease(db)
        await _report(db, job, _rows(("pol", "polizza", 0.9), ("fat", "fattura", 0.9)))

    asyncio.run(world.run(seed))
    assert asyncio.run(world.run(lambda db: _jobs(db, "bozza_perizia"))) == []
