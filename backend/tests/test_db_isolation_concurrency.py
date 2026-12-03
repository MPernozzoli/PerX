"""Concurrency tests: Gmail sync must never starve call handling.

They use real SQLAlchemy QueuePool engines (SQLite file, same pooling code path as
Postgres) so connection checkout, pool exhaustion and timeouts are genuine.
"""
import asyncio
import time
import uuid
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.pool import AsyncAdaptedQueuePool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models.email import EmailProcessingJob, InboundEmailEvent, Mailbox
from app.models.tenant import Tenant
from app.services import gmail_sync_service as gss
from app.services.mailbox_sync_coordinator import MailboxSyncCoordinator


def _engine(tmp_path, name, size, overflow, timeout):
    return create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path}/{name}.db",
        poolclass=AsyncAdaptedQueuePool,
        pool_size=size,
        max_overflow=overflow,
        pool_timeout=timeout,
    )


def _factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


async def _init(engine):
    async with engine.begin() as conn:
        await conn.execute(text("create table if not exists calls (id text primary key, state text)"))


# ---------------------------------------------------------------- coordinator

def test_duplicate_notifications_are_coalesced_not_stacked():
    async def scenario():
        coord = MailboxSyncCoordinator(max_concurrent=2)
        runs = 0

        async def work():
            nonlocal runs
            runs += 1
            await asyncio.sleep(0.05)
            return 1

        outcomes = await asyncio.gather(*[coord.run("mb-1", work, tag=f"evt-{i}") for i in range(25)])
        return runs, outcomes

    runs, outcomes = asyncio.run(scenario())
    leaders = [o for o in outcomes if not o.coalesced]
    assert len(leaders) == 1
    assert runs == 2  # the running pass plus exactly one catch-up pass, not 25
    assert leaders[0].tags == frozenset(f"evt-{i}" for i in range(25))
    assert sum(1 for o in outcomes if o.coalesced) == 24


def test_distinct_mailboxes_run_in_parallel_but_bounded():
    async def scenario():
        coord = MailboxSyncCoordinator(max_concurrent=2)
        active = peak = 0

        async def work():
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.05)
            active -= 1
            return 0

        await asyncio.gather(*[coord.run(f"mb-{i}", work) for i in range(8)])
        return peak

    assert asyncio.run(scenario()) == 2


def test_failure_and_cancellation_release_the_mailbox_slot():
    async def scenario():
        coord = MailboxSyncCoordinator()

        async def boom():
            raise RuntimeError("gmail 500")

        with pytest.raises(RuntimeError):
            await coord.run("mb", boom)
        assert not coord.is_running("mb")

        started = asyncio.Event()

        async def hang():
            started.set()
            await asyncio.sleep(60)
            return 0

        task = asyncio.create_task(coord.run("mb", hang))
        await started.wait()
        assert coord.is_running("mb")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not coord.is_running("mb")

    asyncio.run(scenario())


# ------------------------------------------------- connection not held on I/O

class _SlowClient:
    async def request(self, *_a, **_k):
        await asyncio.sleep(0.4)

        class R:
            status_code = 200
            content = b"{}"

            @staticmethod
            def json():
                return {}

        return R()


def test_gmail_http_call_gives_the_connection_back(tmp_path):
    """One-connection pool: a Gmail call in flight must not block other queries."""
    async def scenario(with_release: bool):
        engine = _engine(tmp_path, f"io{with_release}", 1, 0, 0.2)
        await _init(engine)
        make = _factory(engine)

        async def gmail_side():
            async with make() as db:
                await db.execute(text("select 1"))  # opens the transaction
                token = gss._io_session.set(db if with_release else None)
                try:
                    await gss._gmail(_SlowClient(), "tok", "GET", "/profile")
                finally:
                    gss._io_session.reset(token)

        task = asyncio.create_task(gmail_side())
        await asyncio.sleep(0.1)
        try:
            async with make() as other:
                await other.execute(text("select 1"))
            result = "served"
        except PoolTimeout:
            result = "starved"
        await task
        await engine.dispose()
        return result

    assert asyncio.run(scenario(with_release=True)) == "served"
    assert asyncio.run(scenario(with_release=False)) == "starved"  # control: the old behaviour


# ------------------------------------------------------------- pool isolation

async def _call_operation(make, kind):
    """What a call needs: read the number, write session + log, commit."""
    async with make() as db:
        await db.execute(text("select count(*) from calls"))
        await db.execute(text("insert into calls (id, state) values (:i, :s)"), {"i": str(uuid.uuid4()), "s": kind})
        await db.commit()


async def _gmail_sync_holding(make, seconds):
    async with make() as db:
        await db.execute(text("select count(*) from calls"))
        await asyncio.sleep(seconds)  # worst case: transaction open during Gmail I/O
        await db.commit()


def test_calls_survive_an_intense_gmail_sync_with_isolated_pools(tmp_path):
    async def scenario():
        realtime = _engine(tmp_path, "rt", 3, 2, 2)
        background = _engine(tmp_path, "bg", 2, 1, 30)
        await _init(realtime)
        await _init(background)
        rt, bg = _factory(realtime), _factory(background)

        syncs = [asyncio.create_task(_gmail_sync_holding(bg, 1.0)) for _ in range(12)]
        await asyncio.sleep(0.05)  # background pool is now saturated and queueing
        latencies = []

        async def timed(kind):
            t0 = time.monotonic()
            await _call_operation(rt, kind)
            latencies.append(time.monotonic() - t0)

        kinds = ["inbound", "outbound", "internal"] * 10
        await asyncio.gather(*[timed(k) for k in kinds])
        await asyncio.gather(*syncs)
        await realtime.dispose()
        await background.dispose()
        return latencies

    latencies = asyncio.run(scenario())
    assert len(latencies) == 30
    assert max(latencies) < 0.8, f"calls delayed by Gmail load: {max(latencies):.2f}s"


def test_control_shared_pool_is_starved_by_gmail_sync(tmp_path):
    """Reproduces the production symptom: same load, one shared small pool."""
    async def scenario():
        shared = _engine(tmp_path, "shared", 2, 1, 0.5)
        await _init(shared)
        make = _factory(shared)
        syncs = [asyncio.create_task(_gmail_sync_holding(make, 1.5)) for _ in range(3)]
        await asyncio.sleep(0.05)
        results = await asyncio.gather(*[_call_operation(make, "inbound") for _ in range(5)], return_exceptions=True)
        await asyncio.gather(*syncs, return_exceptions=True)
        await shared.dispose()
        return results

    results = asyncio.run(scenario())
    assert any(isinstance(r, PoolTimeout) for r in results)


# ------------------------------------------------------------------ accept_push

def test_concurrent_pushes_ack_fast_hold_no_locks_and_sync_once(tmp_path, monkeypatch):
    async def scenario():
        api = _engine(tmp_path, "api", 2, 1, 2)
        bg = _engine(tmp_path, "bgp", 2, 1, 30)
        async with api.begin() as conn:
            await conn.run_sync(
                lambda sc: Base.metadata.create_all(
                    sc,
                    tables=[
                        Tenant.__table__,
                        Mailbox.__table__,
                        InboundEmailEvent.__table__,
                        EmailProcessingJob.__table__,
                    ],
                )
            )
        api_make = _factory(api)
        # Share one sqlite file for both pools so the background side sees the rows.
        bg = create_async_engine(api.url, poolclass=AsyncAdaptedQueuePool, pool_size=2, max_overflow=1, pool_timeout=30)
        monkeypatch.setattr(gss, "BackgroundSessionLocal", _factory(bg))

        async with api_make() as db:
            db.add(
                Mailbox(
                    id="mb-1", tenant_id="t-1", label="Studio", provider="gmail",
                    email_address="studio@example.it", auth_type="oauth", active="true",
                )
            )
            await db.commit()

        sync_runs = []

        async def slow_sync(mailbox_id):
            sync_runs.append(mailbox_id)
            await asyncio.sleep(0.4)  # Gmail is slow
            return 3

        monkeypatch.setattr(gss.GmailSyncService, "_sync_one", staticmethod(slow_sync))

        async def push(message_id):
            note = {"email": "studio@example.it", "history_id": "100", "message_id": message_id}
            t0 = time.monotonic()
            async with api_make() as db:
                outcome = await gss.GmailSyncService.accept_push(db, note)
            return outcome, time.monotonic() - t0

        # 10 deliveries of the same Pub/Sub message + 5 distinct ones, all at once.
        results = await asyncio.gather(
            *[push("dup-1") for _ in range(10)], *[push(f"m-{i}") for i in range(5)]
        )
        acked_in = max(elapsed for _, elapsed in results)
        pool_busy_after_ack = api.sync_engine.pool.checkedout()
        await gss.GmailSyncService.drain_background(timeout=10)

        async with api_make() as db:
            events = (await db.execute(text("select provider_event_id, status from inbound_email_events"))).all()
        await api.dispose()
        await bg.dispose()
        return results, acked_in, pool_busy_after_ack, events, sync_runs

    results, acked_in, busy, events, sync_runs = asyncio.run(scenario())
    outcomes = [o for o, _ in results]
    assert set(outcomes) <= {"accepted", "duplicate"}
    assert acked_in < 0.35, "push must be acknowledged without waiting for the Gmail import"
    assert busy == 0, "no API connection may stay checked out after the acknowledgement"
    assert sorted(e[0] for e in events) == sorted(["dup-1"] + [f"m-{i}" for i in range(5)])
    assert all(status == "processed" for _, status in events)
    assert len(sync_runs) <= 2, f"16 notifications must coalesce, ran {len(sync_runs)} syncs"


# --------------------------------------------------------- ring path hardening

class _FakeBind:
    class dialect:
        name = "sqlite"


class _FakeDb:
    def __init__(self):
        self.savepoints = 0
        self.rolled_back = 0

    def get_bind(self):
        return _FakeBind()

    @asynccontextmanager
    async def begin_nested(self):
        self.savepoints += 1
        try:
            yield
        except BaseException:
            self.rolled_back += 1
            raise


def test_caller_lookup_failure_never_blocks_the_ring(monkeypatch):
    from app.services import livekit_webhook_service as lw

    class Boom:
        async def resolve_caller(self, *a, **k):
            raise RuntimeError("canceling statement due to statement timeout")

    monkeypatch.setattr(lw, "CommunicationContactResolver", Boom)
    db = _FakeDb()
    service = lw.LiveKitWebhookService.__new__(lw.LiveKitWebhookService)
    result = asyncio.run(service._resolve_caller_best_effort(db, "t-1", "+390123456789"))
    assert result is None
    assert db.savepoints == 1 and db.rolled_back == 1  # only the lookup was rolled back


def test_caller_lookup_success_returns_context(monkeypatch):
    from app.services import livekit_webhook_service as lw

    sentinel = object()

    class Ok:
        async def resolve_caller(self, *a, **k):
            return sentinel

    monkeypatch.setattr(lw, "CommunicationContactResolver", Ok)
    service = lw.LiveKitWebhookService.__new__(lw.LiveKitWebhookService)
    assert asyncio.run(service._resolve_caller_best_effort(_FakeDb(), "t-1", "+39")) is sentinel


# ------------------------------------------------------- multi-instance lease

def test_sync_is_skipped_when_another_instance_holds_the_lease(monkeypatch):
    @asynccontextmanager
    async def other_instance_has_it(_mailbox_id):
        yield False

    called = []

    async def must_not_run(_mailbox_id):
        called.append(_mailbox_id)
        return 1

    monkeypatch.setattr(gss, "mailbox_lease", other_instance_has_it)
    monkeypatch.setattr(gss.GmailSyncService, "_sync_one_leased", staticmethod(must_not_run))
    assert asyncio.run(gss.GmailSyncService._sync_one("mb-1")) == 0
    assert called == []


def test_lease_is_granted_off_postgres(monkeypatch):
    class _Sqlite:
        class dialect:
            name = "sqlite"

    monkeypatch.setattr(gss, "background_engine", _Sqlite)

    async def scenario():
        async with gss.mailbox_lease("mb-1") as granted:
            return granted

    assert asyncio.run(scenario()) is True


# ------------------------------------------- one ring per phone call

def test_webhooks_of_the_same_call_are_handled_one_at_a_time(monkeypatch):
    from app.services import livekit_webhook_service as lw

    active = {}
    peak = {}

    async def fake_handle(self, db, payload, started):
        room = payload["room"]["name"]
        active[room] = active.get(room, 0) + 1
        peak[room] = max(peak.get(room, 0), active[room])
        await asyncio.sleep(0.05)
        active[room] -= 1
        return {"status": "ok"}

    monkeypatch.setattr(lw.LiveKitWebhookService, "_handle", fake_handle)
    service = lw.LiveKitWebhookService.__new__(lw.LiveKitWebhookService)

    def payload(room, n):
        return {"id": f"evt-{room}-{n}", "event": "participant_joined", "room": {"name": room}}

    async def scenario():
        db = _FakeDb()
        await asyncio.gather(
            *[service.handle(db, payload("call-A", n)) for n in range(6)],
            *[service.handle(db, payload("call-B", n)) for n in range(6)],
        )

    asyncio.run(scenario())
    assert peak == {"call-A": 1, "call-B": 1}  # serialized per call, parallel across calls


def test_duplicate_sessions_of_one_provider_call_ring_once():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from app.services.communication_service import CommunicationService

    def row(sid, provider_id, minute):
        return SimpleNamespace(id=sid, provider_session_id=provider_id,
                               created_at=datetime(2026, 12, 3, 10, minute, tzinfo=timezone.utc)), f"call-{sid}"

    rows = [row("s2", "sip-1", 2), row("s1", "sip-1", 1), row("s3", "sip-2", 3), row("s4", None, 4), row("s5", None, 5)]
    kept = [r[0].id for r in CommunicationService._one_row_per_provider_call(rows)]
    assert kept == ["s5", "s4", "s3", "s1"]  # newest first, one session per SIP call
