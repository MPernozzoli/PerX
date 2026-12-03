"""Stati coerenti: slug PerX, codice del tenant e scelta manuale del perito stanno in campi diversi (P0.2)."""
import asyncio
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.domain.chiari_states import CHIARI_STATES, CHIARI_TO_PERX
from app.domain.regia_invariants import META_STATES
from app.domain.regia_scala import ESITI_FASE
from app.models.claim import Claim
from app.models.process_job import ProcessJob
from app.models.regia import ClaimWorkflow
from app.services import regia_service
from app.services.regia_service import RegiaError, RegiaService

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


class FakeDb:
    def __init__(self, claim, workflow):
        self.claim, self.workflow = claim, workflow

    async def get(self, model, key):
        return {Claim: self.claim, ClaimWorkflow: self.workflow}.get(model)

    async def flush(self):
        pass


def _setup(monkeypatch, *, job=None, is_meta=False):
    claim = Claim(id="c-1", tenant_id="t-1", stato_corrente="da_gestire_tradizionale", stato_substati=[])
    workflow = ClaimWorkflow(claim_id="c-1", tenant_id="t-1")

    async def _claim(db, tenant_id, claim_id):
        return claim

    async def _state(db, tenant_id, code):
        return SimpleNamespace(is_meta=is_meta)

    async def _workflow(db, _claim_obj):
        return workflow

    async def _open_job(db, tenant_id, claim_id, job_id):
        return job

    monkeypatch.setattr(regia_service, "_claim", _claim)
    monkeypatch.setattr(regia_service, "_state", _state)
    monkeypatch.setattr(regia_service, "_workflow", _workflow)
    monkeypatch.setattr(regia_service, "_open_job", _open_job)
    return claim, workflow


SETTABLE = [state["code"] for state in CHIARI_STATES if not state["is_meta"]]


def test_the_mapping_covers_every_chiari_state():
    assert {state["code"] for state in CHIARI_STATES} == set(CHIARI_TO_PERX)


@pytest.mark.parametrize("code", SETTABLE)
def test_perito_choice_sets_perx_slug_tenant_code_and_manual_choice(monkeypatch, code):
    claim, workflow = _setup(monkeypatch)
    asyncio.run(RegiaService.set_state(FakeDb(claim, workflow), tenant_id="t-1", claim_id="c-1", code=code, source="perito"))
    assert claim.stato_corrente == CHIARI_TO_PERX[code]
    assert workflow.tenant_state_code == code
    assert workflow.manual_state_code == code and workflow.manual_state_at is not None


@pytest.mark.parametrize("code", SETTABLE)
def test_agent_choice_inside_a_job_is_not_a_manual_choice(monkeypatch, code):
    job = SimpleNamespace(started_at=NOW)
    claim, workflow = _setup(monkeypatch, job=job)
    asyncio.run(
        RegiaService.set_state(FakeDb(claim, workflow), tenant_id="t-1", claim_id="c-1", code=code, source="agente", job_id="j")
    )
    assert claim.stato_corrente == CHIARI_TO_PERX[code]
    assert workflow.tenant_state_code == code
    assert workflow.manual_state_code is None and workflow.manual_state_at is None


def test_agent_cannot_change_state_without_an_open_job_or_after_a_manual_choice(monkeypatch):
    claim, workflow = _setup(monkeypatch, job=None)
    with pytest.raises(RegiaError):
        asyncio.run(RegiaService.set_state(FakeDb(claim, workflow), tenant_id="t-1", claim_id="c-1", code="DA_CHIUDERE", source="agente"))
    claim, workflow = _setup(monkeypatch, job=SimpleNamespace(started_at=NOW))
    workflow.manual_state_at = NOW + timedelta(minutes=1)
    with pytest.raises(RegiaError):
        asyncio.run(RegiaService.set_state(FakeDb(claim, workflow), tenant_id="t-1", claim_id="c-1", code="DA_CHIUDERE", source="agente", job_id="j"))
    assert workflow.tenant_state_code is None


@pytest.mark.parametrize("code", sorted(META_STATES))
def test_meta_states_are_never_set(monkeypatch, code):
    claim, workflow = _setup(monkeypatch, is_meta=True)
    with pytest.raises(RegiaError):
        asyncio.run(RegiaService.set_state(FakeDb(claim, workflow), tenant_id="t-1", claim_id="c-1", code=code, source="perito"))


def test_a_state_unknown_to_the_chiari_mapping_is_kept_as_is(monkeypatch):
    claim, workflow = _setup(monkeypatch)
    asyncio.run(RegiaService.set_state(FakeDb(claim, workflow), tenant_id="t-1", claim_id="c-1", code="altro_studio", source="perito"))
    assert claim.stato_corrente == "altro_studio" and workflow.tenant_state_code == "altro_studio"


@pytest.mark.parametrize("phase,outcome", sorted(ESITI_FASE.items()))
def test_exhausted_attempts_keep_the_tenant_outcome(phase, outcome):
    claim = Claim(id="c-1", tenant_id="t-1", stato_corrente="in_gestione", stato_substati=[])
    workflow = ClaimWorkflow(claim_id="c-1", tenant_id="t-1")
    job = ProcessJob(id="j", tenant_id="t-1", claim_id="c-1", phase=phase, outcome=outcome, started_at=NOW)
    asyncio.run(regia_service._apply_review_state(FakeDb(claim, workflow), job))
    assert claim.stato_corrente == "da_revisionare"
    assert workflow.tenant_state_code == outcome


def test_three_phases_give_three_distinct_tenant_codes():
    assert len(set(ESITI_FASE.values())) == 3


def test_manual_choice_after_the_job_started_is_not_overwritten():
    claim = Claim(id="c-1", tenant_id="t-1", stato_corrente="atto_inviato", stato_substati=[])
    workflow = ClaimWorkflow(
        claim_id="c-1", tenant_id="t-1", tenant_state_code="ATTO_INVIATO",
        manual_state_code="ATTO_INVIATO", manual_state_at=NOW + timedelta(minutes=5),
    )
    job = ProcessJob(id="j", tenant_id="t-1", claim_id="c-1", phase="nuovo_incarico", outcome="DAL_PERITO", started_at=NOW)
    asyncio.run(regia_service._apply_review_state(FakeDb(claim, workflow), job))
    assert claim.stato_corrente == "atto_inviato" and workflow.tenant_state_code == "ATTO_INVIATO"


def _migration():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "047_chiari_tenant_state_code.py"
    spec = importlib.util.spec_from_file_location("migration_047", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_moves_the_imported_code_and_keeps_only_real_manual_choices():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text(
            "CREATE TABLE claim_workflows (claim_id TEXT PRIMARY KEY, manual_state_code TEXT, manual_state_at TIMESTAMP)"
        ))
        conn.execute(sa.text(
            "INSERT INTO claim_workflows VALUES ('importata', 'DAL_PERITO', NULL), "
            "('scelta', 'CHIUSO', '2026-12-01 10:00:00'), ('vuota', NULL, NULL)"
        ))
        migration = _migration()
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        rows = {r[0]: r[1:] for r in conn.execute(sa.text(
            "SELECT claim_id, tenant_state_code, manual_state_code, manual_state_at FROM claim_workflows"
        ))}
        assert rows["importata"] == ("DAL_PERITO", None, None)
        assert rows["scelta"][:2] == ("CHIUSO", "CHIUSO") and rows["scelta"][2] is not None
        assert rows["vuota"] == (None, None, None)
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        columns = {c["name"] for c in sa.inspect(conn).get_columns("claim_workflows")}
        assert "tenant_state_code" not in columns
        restored = dict(conn.execute(sa.text("SELECT claim_id, manual_state_code FROM claim_workflows")).all())
        assert restored["importata"] == "DAL_PERITO" and restored["scelta"] == "CHIUSO"
