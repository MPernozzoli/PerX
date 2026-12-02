import asyncio

import pytest
from fastapi import HTTPException

from app.api.v1.routes_agent_bridge import agent_context, create_agent_token, read_delegated_claim
from app.core.security import create_access_token, get_current_user
from app.models.claim import Claim
from app.models.user import User


class FakeDb:
    def __init__(self, owner, claim):
        self.owner = owner
        self.claim = claim

    async def get(self, model, key):
        if model is User and key == self.owner.id:
            return self.owner
        if model is Claim and key == self.claim.id:
            return self.claim
        return None


def test_agent_token_is_bound_to_one_claim_and_rejected_by_human_routes():
    owner = User(id="user-1", tenant_id="tenant-1", is_active=True)
    claim = Claim(id="claim-1", tenant_id="tenant-1", external_ref="26-123456", stato_corrente="chiusa")
    db = FakeDb(owner, claim)
    token = create_agent_token(owner, claim.id, "Test agent")

    context = asyncio.run(agent_context(token=token, db=db))
    assert asyncio.run(read_delegated_claim(context))["external_ref"] == "26-123456"
    with pytest.raises(HTTPException) as error:
        asyncio.run(get_current_user(token=token, db=db))
    assert error.value.status_code == 403

    # Cambiare tenant o disabilitare il titolare revoca l'accesso anche prima
    # della scadenza del token.
    claim.tenant_id = "tenant-2"
    with pytest.raises(HTTPException):
        asyncio.run(agent_context(token=token, db=db))
    claim.tenant_id = "tenant-1"
    owner.is_active = False
    with pytest.raises(HTTPException):
        asyncio.run(agent_context(token=token, db=db))


def test_normal_user_token_is_not_an_agent_delegation():
    owner = User(id="user-1", tenant_id="tenant-1", is_active=True)
    claim = Claim(id="claim-1", tenant_id="tenant-1")
    token = create_access_token({"sub": owner.id, "tenant_id": owner.tenant_id})
    with pytest.raises(HTTPException):
        asyncio.run(agent_context(token=token, db=FakeDb(owner, claim)))


def test_http_delegation_only_exposes_selected_tenant_claim():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.v1.routes_agent_bridge import router
    from app.core.database import get_db
    from app.core.security import get_current_active_user

    owner = User(id="user-1", tenant_id="tenant-1", is_active=True)
    claim = Claim(id="claim-1", tenant_id="tenant-1", external_ref="26-123456", stato_corrente="chiusa")
    db = FakeDb(owner, claim)
    app = FastAPI()
    app.include_router(router, prefix="/agent")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: owner

    with TestClient(app) as client:
        delegation = client.post("/agent/delegations", json={"claim_id": claim.id, "agent_name": "Test"})
        assert delegation.status_code == 201
        data = delegation.json()
        assert data["capabilities"] == ["read_claim", "open_question"]
        assert data["expires_in"] == 900
        response = client.get("/agent/claim", headers={"Authorization": f"Bearer {data['access_token']}"})
        assert response.status_code == 200
        assert response.json()["id"] == claim.id
        claim.tenant_id = "other-tenant"
        assert client.get("/agent/claim", headers={"Authorization": f"Bearer {data['access_token']}"}).status_code == 401
        assert client.post("/agent/delegations", json={"claim_id": claim.id, "agent_name": "Test"}).status_code == 404
