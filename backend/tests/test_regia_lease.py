"""Assegnazione dei lavori Regia: capacità del worker, un solo Chrome, lease scaduti."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.process_job import ProcessJob
from app.models.tenant import Tenant  # noqa: F401  (serve alla chiave esterna)
from app.services.regia_service import RegiaService

PAST = datetime.now(timezone.utc) - timedelta(hours=1)


def _job(job_id, job_type="importi", *, resource="nessuna", level="L0", priority=0, claim=None, **extra):
    return ProcessJob(
        id=job_id, tenant_id="t-1", claim_id=claim or f"claim-{job_id}", job_type=job_type,
        status=extra.pop("status", "pending"), input_json={}, phase="nuovo_incarico", resource=resource,
        model_level=level, priority=priority, available_at=PAST, **extra,
    )


@pytest.fixture
def run(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/lease.db")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def go(jobs, *calls):
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync: Tenant.__table__.create(sync))
            await conn.run_sync(lambda sync: ProcessJob.__table__.create(sync))
        async with factory() as db:
            # Salesforce connesso: i lavori Chrome di questi test non aspettano un login.
            db.add(Tenant(
                id="t-1", name="Studio", slug="prova",
                settings_json={"regia_coda": {"portali": {"salesforce": {"attiva": True, "fonte": "estensione"}}}},
            ))
            db.add_all(jobs)
            await db.commit()
        results = []
        for kwargs in calls:
            async with factory() as db:
                job = await RegiaService.lease_next(db, tenant_id="t-1", **kwargs)
                await db.commit()
                results.append(job.id if job else None)
        await engine.dispose()
        return results

    return lambda jobs, *calls: asyncio.run(go(jobs, *calls))


def test_worker_only_gets_the_job_types_it_declares(run):
    jobs = [
        _job("mail", "classifica_mail", resource="modello_locale", level="L1", priority=5),
        _job("importi", "importi"),
    ]
    only_l0 = dict(worker_id="w", mac_idle=True, supported_job_types=["importi"])
    assert run(jobs, only_l0, only_l0) == ["importi", None]


def test_worker_does_not_take_levels_or_resources_it_cannot_serve(run):
    jobs = [
        _job("cloud", "giudizio", resource="cloud", level="L3", priority=9),
        _job("locale", "classifica_mail", resource="modello_locale", level="L1"),
    ]
    mac = dict(worker_id="w", mac_idle=True, supported_model_levels=["L0", "L1"], supported_resources=["nessuna", "modello_locale"])
    assert run(jobs, mac) == ["locale"]


def test_only_one_chrome_job_runs_at_a_time(run):
    jobs = [_job("a", "compila_portale", resource="chrome"), _job("b", "compila_portale", resource="chrome"), _job("c")]
    call = dict(worker_id="w", mac_idle=True)
    assert run(jobs, call, dict(worker_id="w2", mac_idle=True), dict(worker_id="w3", mac_idle=True)) == ["a", "c", None]


def test_local_model_jobs_wait_for_an_idle_mac(run):
    jobs = [_job("mail", "classifica_mail", resource="modello_locale", level="L1")]
    assert run(jobs, dict(worker_id="w", mac_idle=False), dict(worker_id="w", mac_idle=True)) == [None, "mail"]


def test_higher_priority_goes_first_and_ties_follow_age(run):
    jobs = [_job("old", priority=0), _job("urgent", priority=10), _job("new", priority=0)]
    call = dict(worker_id="w", mac_idle=True)
    assert run(jobs, call, call, call) == ["urgent", "old", "new"]


def test_expired_lease_is_reclaimed_and_a_live_one_is_not(run):
    now = datetime.now(timezone.utc)
    jobs = [
        _job("dead", status="processing", lease_owner="old-worker", lease_expires_at=now - timedelta(minutes=5)),
        _job("alive", status="processing", lease_owner="other", lease_expires_at=now + timedelta(minutes=5)),
    ]
    call = dict(worker_id="new-worker", mac_idle=True)
    assert run(jobs, call, call) == ["dead", None]
