"""Perito e worker/agente: chi può fare cosa sulla Regia (P0.1)."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import routes_auth, routes_regia
from app.api.v1.routes_agent_bridge import create_agent_token
from app.core.agent_access import create_worker_token
from app.core.database import get_db
from app.core.security import create_access_token
from app.models.claim import Claim
from app.models.regia import ClaimEstimateRevision
from app.models.user import User
from app.services.regia_proattivita_service import ProattivitaService
from app.services.regia_service import RegiaError, RegiaService


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class FakeDb:
    """Solo il necessario: lookup dell'utente e commit."""

    def __init__(self, owner):
        self.owner = owner

    async def get(self, model, key):
        if model is User and key == self.owner.id:
            return self.owner
        return None

    async def execute(self, _query):
        return _Result(self.owner)

    async def commit(self):
        pass


@pytest.fixture
def owner():
    return User(id="user-1", tenant_id="tenant-1", is_active=True)


@pytest.fixture
def client(owner):
    app = FastAPI()
    app.include_router(routes_regia.router, prefix="/regia")
    app.include_router(routes_auth.router, prefix="/auth")
    db = FakeDb(owner)
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _human(owner):
    return _auth(create_access_token({"sub": owner.id, "tenant_id": owner.tenant_id}))


def _worker(owner):
    return _auth(create_worker_token(owner, "Mac di prova"))


@pytest.fixture
def forbid_service(monkeypatch):
    """Le decisioni del perito non devono mai arrivare al servizio con un token agente."""
    calls = []

    def blocked(name):
        async def _fail(*args, **kwargs):
            calls.append(name)
            raise RegiaError("Revisione non trovata")  # 404: la richiesta è arrivata al servizio

        return _fail

    for name in ("approve_revision", "answer_question", "confirm_rule", "register_signed_iban"):
        monkeypatch.setattr(RegiaService, name, staticmethod(blocked(name)))
    return calls


PERITO_ONLY = [
    ("/regia/revisioni/rev-1/approva", {}),
    ("/regia/questioni/q-1/risposta", {"answer_text": "ok", "scope": "pratica"}),
    ("/regia/regole/r-1/conferma", {}),
    ("/regia/pratiche/c-1/atto-firmato/iban", {"iban": "IT60X0542811101000000123456"}),
]


@pytest.mark.parametrize("path,body", PERITO_ONLY)
def test_worker_token_cannot_take_perito_decisions(client, owner, forbid_service, path, body):
    assert client.post(path, json=body, headers=_worker(owner)).status_code == 403
    assert forbid_service == []
    # la sessione del perito arriva invece al servizio (qui risponde «non trovato»)
    assert client.post(path, json=body, headers=_human(owner)).status_code == 404
    assert len(forbid_service) == 1


def test_claim_delegation_token_is_not_valid_for_regia(client, owner):
    token = create_agent_token(owner, "claim-1", "Agente esterno")
    assert client.get("/regia/lavori", headers=_auth(token)).status_code == 403
    assert client.post("/regia/lavori/prendi", json={"worker_id": "w"}, headers=_auth(token)).status_code == 403


def test_worker_token_for_inactive_or_moved_owner_is_refused(client, owner):
    headers = _worker(owner)
    owner.tenant_id = "tenant-2"
    assert client.get("/regia/lavori", headers=headers).status_code == 403
    owner.tenant_id = "tenant-1"
    owner.is_active = False
    assert client.get("/regia/lavori", headers=headers).status_code == 403


def test_worker_can_lease_but_state_change_is_not_a_perito_choice(client, owner, monkeypatch):
    seen = {}

    async def fake_lease(db, **kwargs):
        seen["lease"] = kwargs
        return None

    async def fake_set_state(db, **kwargs):
        seen.setdefault("sources", []).append(kwargs["source"])
        return Claim(id=kwargs["claim_id"], tenant_id=kwargs["tenant_id"], stato_corrente=kwargs["code"])

    monkeypatch.setattr(RegiaService, "lease_next", staticmethod(fake_lease))
    monkeypatch.setattr(RegiaService, "set_state", staticmethod(fake_set_state))

    assert client.post("/regia/lavori/prendi", json={"worker_id": "w"}, headers=_worker(owner)).status_code == 200
    assert seen["lease"]["tenant_id"] == "tenant-1"
    body = {"code": "DAL_PERITO", "job_id": "job-1"}
    assert client.post("/regia/pratiche/c-1/stato", json=body, headers=_worker(owner)).status_code == 200
    assert client.post("/regia/pratiche/c-1/stato", json=body, headers=_human(owner)).status_code == 200
    assert seen["sources"] == ["agente", "perito"]


def test_worker_cannot_force_an_amount_below_the_proposed_one(client, owner, monkeypatch):
    saved = []

    async def fake_save(db, **kwargs):
        saved.append(kwargs["amount_exception_reason"])
        raise RegiaError("Pratica non trovata")

    monkeypatch.setattr(RegiaService, "save_revision", staticmethod(fake_save))
    body = {
        "revision_number": 2,
        "input_json": {},
        "calculation_json": {},
        "amount_exception_reason": "il perito ha deciso di ridurre",
    }
    assert client.post("/regia/pratiche/c-1/revisioni", json=body, headers=_worker(owner)).status_code == 403
    assert saved == []
    assert client.post("/regia/pratiche/c-1/revisioni", json=body, headers=_human(owner)).status_code == 404
    body.pop("amount_exception_reason")
    assert client.post("/regia/pratiche/c-1/revisioni", json=body, headers=_worker(owner)).status_code == 404
    assert saved == ["il perito ha deciso di ridurre", None]


def test_only_the_perito_session_issues_a_worker_token(client, owner, monkeypatch):
    async def no_jobs(db, tenant_id):
        return []

    monkeypatch.setattr(RegiaService, "list_jobs", staticmethod(no_jobs))
    issued = client.post("/auth/agent-token", json={"agent_name": "Mac di Massimo"}, headers=_human(owner))
    assert issued.status_code == 200
    assert issued.json()["purpose"] == "regia_worker"
    assert client.get("/regia/lavori", headers=_auth(issued.json()["access_token"])).status_code == 200
    # un worker non può generarsi altri token, né usarli come sessione umana
    assert client.post("/auth/agent-token", json={}, headers=_auth(issued.json()["access_token"])).status_code == 403
    assert client.get("/auth/me", headers=_auth(issued.json()["access_token"])).status_code == 403


class _RevisionDb:
    def __init__(self, revision, latest):
        self.revision = revision
        self.latest = latest

    async def get(self, model, key):
        return self.revision if model is ClaimEstimateRevision else None

    async def execute(self, _query):
        return _Result(self.latest)

    async def flush(self):
        pass


def _revision(number, **extra):
    return ClaimEstimateRevision(
        id=f"rev-{number}", tenant_id="tenant-1", claim_id="claim-1", revision_number=number, **extra
    )


def test_a_superseded_revision_cannot_be_approved():
    perito = SimpleNamespace(id="user-1")
    old = _revision(1)
    with pytest.raises(RegiaError):
        asyncio.run(RegiaService.approve_revision(_RevisionDb(old, 2), tenant_id="tenant-1", revision_id=old.id, user=perito))
    marked = _revision(2, superseded_at=datetime.now(timezone.utc))
    with pytest.raises(RegiaError):
        asyncio.run(RegiaService.approve_revision(_RevisionDb(marked, 2), tenant_id="tenant-1", revision_id=marked.id, user=perito))
    assert old.approved_at is None and marked.approved_at is None


def test_the_latest_revision_can_be_approved_once():
    perito = SimpleNamespace(id="user-1")
    latest = _revision(2)
    done = asyncio.run(
        RegiaService.approve_revision(_RevisionDb(latest, 2), tenant_id="tenant-1", revision_id=latest.id, user=perito)
    )
    assert done.approved_at is not None and done.approved_by_user_id == "user-1"
    first = done.approved_at
    again = asyncio.run(
        RegiaService.approve_revision(_RevisionDb(latest, 2), tenant_id="tenant-1", revision_id=latest.id, user=perito)
    )
    assert again.approved_at == first


def test_worker_token_cannot_confirm_a_closure_proposal(client, owner, monkeypatch):
    calls = []

    async def blocked(*args, **kwargs):
        calls.append(1)
        raise RegiaError("Nessuna proposta di chiusura pronta da confermare")

    monkeypatch.setattr(ProattivitaService, "confirm_closure", staticmethod(blocked))
    path = "/regia/pratiche/c-1/chiusura/conferma"
    assert client.post(path, headers=_worker(owner)).status_code == 403
    assert calls == []
    assert client.post(path, headers=_human(owner)).status_code == 409  # la sessione del perito arriva al servizio
    assert len(calls) == 1


def test_worker_token_can_plan_read_materials_and_use_the_exclusion_table(client, owner, monkeypatch):
    seen = {}

    async def fake_plan(db, **kwargs):
        seen["plan"] = kwargs
        return []

    async def fake_materials(db, **kwargs):
        seen["materials"] = kwargs
        return {"items": []}

    monkeypatch.setattr(ProattivitaService, "plan_work", staticmethod(fake_plan))
    monkeypatch.setattr(ProattivitaService, "job_materials", staticmethod(fake_materials))
    headers = _worker(owner)
    assert client.post("/regia/pianifica", headers=headers).json() == {"creati": []}
    assert seen["plan"]["tenant_id"] == "tenant-1"
    assert client.get("/regia/lavori/j-1/materiali?worker_id=mac-1", headers=headers).status_code == 200
    assert seen["materials"] == {"tenant_id": "tenant-1", "job_id": "j-1", "worker_id": "mac-1"}
    body = {"voci": [{"id": "a", "categoria": "danno_immateriale"}], "clausole": []}
    answer = client.post("/regia/esclusioni", json=body, headers=headers)
    assert answer.status_code == 200 and answer.json()["decisioni"][0]["ammessa"] is False
    assert client.get("/regia/lavori/j-1/materiali/segreto/x?worker_id=mac-1", headers=headers).status_code == 404
