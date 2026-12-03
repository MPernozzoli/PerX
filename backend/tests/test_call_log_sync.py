"""Call log + contact suggestions: tenant/user isolation and multi-client consistency."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.database import Base
import app.models  # noqa: F401  (registers every table)
from app.models.claim import Claim
from app.models.claim_assignment import ClaimAssignment
from app.models.communication import Call, CallParticipant, CommunicationSession
from app.models.rubrica import RubricaAgente, RubricaAgenzia, RubricaLiquidatore
from app.models.tenant import Tenant
from app.models.user import User
from app.services.call_log_service import CallLogService, ContactSuggestionService


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


NOW = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)


async def _db(tmp_path):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path}/{uuid.uuid4().hex}.db", poolclass=AsyncAdaptedQueuePool, pool_size=4
    )
    tables = [
        Tenant, User, Claim, ClaimAssignment, CommunicationSession, Call, CallParticipant, RubricaAgenzia,
        RubricaAgente, RubricaLiquidatore,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=[m.__table__ for m in tables]))
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


def _user(uid, tenant, name, ext=None):
    return User(
        id=uid, tenant_id=tenant, email=f"{uid}@x.it", full_name=name, password_hash="x",
        is_active=True, extension_number=ext, extension_enabled=bool(ext),
    )


def _call(db, sid, tenant, creator, callee, *, direction, state, number, name=None, answered_by=None,
          answered_at=None, minutes=0, claim_id=None):
    created = NOW + timedelta(minutes=minutes)
    db.add(CommunicationSession(
        id=sid, tenant_id=tenant, created_by_user_id=creator, answered_by_user_id=answered_by,
        destination_type="external_phone", transport="livekit", state=state, display_name=name,
        claim_id=claim_id, created_at=created, updated_at=created,
    ))
    db.add(Call(
        id=f"c-{sid}", tenant_id=tenant, session_id=sid, direction=direction, state=state,
        from_value=number if direction == "inbound" else None, to_value=number if direction == "outbound" else None,
        answered_at=answered_at, created_at=created, updated_at=created,
    ))
    for uid, role in ((callee, "callee"), (creator, "caller")):
        if uid:
            db.add(CallParticipant(
                id=f"p-{sid}-{uid}", tenant_id=tenant, session_id=sid, call_id=f"c-{sid}",
                participant_type="internal_user", user_id=uid, role=role,
            ))


def test_every_client_of_a_user_sees_the_same_log_and_other_users_do_not(tmp_path):
    async def scenario():
        engine, make = await _db(tmp_path)
        async with make() as db:
            db.add_all([Tenant(id="t1", name="Studio 1", slug="t1"), Tenant(id="t2", name="Studio 2", slug="t2")])
            me, colleague, stranger = _user("u-me", "t1", "Io", "101"), _user("u-col", "t1", "Collega", "102"), _user("u-x", "t2", "Estraneo")
            db.add_all([me, colleague, stranger])
            await db.flush()
            # Missed PSTN call rung to me; one answered by my colleague; one I placed; a foreign tenant's call.
            _call(db, "s-missed", "t1", None, "u-me", direction="inbound", state="ended", number="+39333111", minutes=1)
            _call(db, "s-else", "t1", None, "u-me", direction="inbound", state="ended", number="+39333222",
                  answered_by="u-col", answered_at=NOW, minutes=2)
            _call(db, "s-out", "t1", "u-me", None, direction="outbound", state="ended", number="+39333333",
                  answered_by="u-me", answered_at=NOW, minutes=3)
            _call(db, "s-foreign", "t2", None, "u-x", direction="inbound", state="ended", number="+39444", minutes=4)
            await db.commit()
        async with make() as mac, make() as lite:  # two independent clients, same user
            a = await CallLogService.list_entries(mac, me)
            b = await CallLogService.list_entries(lite, me)
        await engine.dispose()
        return a, b

    a, b = asyncio.run(scenario())
    assert [i.id for i in a.items] == [i.id for i in b.items] == ["s-out", "s-else", "s-missed"]
    by_id = {i.id: i for i in a.items}
    assert by_id["s-missed"].outcome == "missed" and by_id["s-missed"].is_missed
    assert by_id["s-else"].outcome == "handled_elsewhere" and not by_id["s-else"].is_missed
    assert by_id["s-out"].direction == "outbound" and by_id["s-out"].outcome == "answered"
    assert "s-foreign" not in by_id


def test_offline_client_catches_up_with_delta_sync(tmp_path):
    async def scenario():
        engine, make = await _db(tmp_path)
        async with make() as db:
            db.add(Tenant(id="t1", name="Studio", slug="t1"))
            db.add(_user("u-me", "t1", "Io"))
            await db.flush()
            _call(db, "s-old", "t1", None, "u-me", direction="inbound", state="ended", number="+39111", minutes=-60)
            await db.commit()
        me = _user("u-me", "t1", "Io")
        async with make() as db:
            first = await CallLogService.list_entries(db, me)
        cursor = first.server_time - timedelta(seconds=1)
        # While this client is offline the phone call is received and handled on another client.
        async with make() as db:
            cursor = NOW + timedelta(minutes=9)
            _call(db, "s-new", "t1", None, "u-me", direction="inbound", state="ended", number="+39222",
                  answered_by="u-me", answered_at=NOW, minutes=10)
            await db.commit()
        async with make() as db:
            delta = await CallLogService.list_entries(db, me, updated_since=cursor)
        await engine.dispose()
        return delta

    delta = asyncio.run(scenario())
    assert [i.id for i in delta.items] == ["s-new"]
    assert delta.items[0].answered_by_me


def test_suggestions_are_scoped_to_tenant_and_user(tmp_path):
    async def scenario():
        engine, make = await _db(tmp_path)
        async with make() as db:
            db.add_all([Tenant(id="t1", name="A", slug="t1"), Tenant(id="t2", name="B", slug="t2")])
            me, other_user = _user("u-me", "t1", "Io"), _user("u-other", "t1", "Anna Collega", "105")
            foreign = _user("u-foreign", "t2", "Luca Altro", "106")
            db.add_all([me, other_user, foreign])
            await db.flush()
            db.add_all([
                RubricaAgenzia(id="ag1", tenant_id="t1", nome="Agenzia Milano", telefono="02555010", is_active=True),
                RubricaAgenzia(id="ag2", tenant_id="t2", nome="Agenzia Segreta", telefono="06000000", is_active=True),
            ])
            db.add(Claim(id="cl1", tenant_id="t1", external_ref="26-1", stato_corrente="SV012",
                         nome_assicurato="Mario Rossi", telefono_assicurato="+393331234567"))
            db.add(Claim(id="cl2", tenant_id="t1", external_ref="26-2", stato_corrente="SV012",
                         nome_assicurato="Non Mio", telefono_assicurato="+390000000"))
            db.add(ClaimAssignment(id="as1", tenant_id="t1", claim_id="cl1", assignee_user_id="u-me"))
            _call(db, "s1", "t1", "u-me", None, direction="outbound", state="ended", number="+393999000",
                  name="Cliente Frequente", answered_by="u-me", answered_at=NOW)
            await db.commit()
        async with make() as db:
            suggestions = await ContactSuggestionService.suggest(db, me)
            filtered = await ContactSuggestionService.suggest(db, me, "mario")
        await engine.dispose()
        return suggestions, filtered

    suggestions, filtered = asyncio.run(scenario())
    names = {i.display_name for i in suggestions.items}
    assert {"Cliente Frequente", "Anna Collega", "Agenzia Milano", "Mario Rossi"} <= names
    assert not names & {"Luca Altro", "Agenzia Segreta", "Non Mio", "Io"}  # other tenant, unassigned claim, self
    assert [i.display_name for i in filtered.items] == ["Mario Rossi"]
