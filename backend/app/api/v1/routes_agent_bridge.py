"""Ponte HTTP circoscritto per agenti esterni, indipendente dal tenant.

Un utente autenticato delega una singola pratica per 15 minuti. Il token
consente soltanto lettura sintetica e apertura di questioni per il perito;
non è una sessione utente e non consente approvazioni o azioni esterne.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_current_active_user, oauth2_scheme
from app.models.claim import Claim
from app.models.user import User
from app.services.regia_service import RegiaService

router = APIRouter()
AGENT_TOKEN_SECONDS = 900


class DelegationRequest(BaseModel):
    claim_id: str = Field(min_length=1, max_length=128)
    agent_name: str = Field(min_length=1, max_length=80)


class AgentQuestion(BaseModel):
    description: str = Field(min_length=1, max_length=4000)
    evidence: dict[str, Any] | list[Any] | None = None
    recommendation: str | None = Field(default=None, max_length=4000)


def create_agent_token(user: User, claim_id: str, agent_name: str) -> str:
    return create_access_token(
        data={
            "sub": f"agent:{uuid.uuid4()}",
            "act": "agent",
            "purpose": "claim_collaboration",
            "owner_id": user.id,
            "tenant_id": user.tenant_id,
            "claim_id": claim_id,
            "agent_name": agent_name.strip(),
        },
        expires_delta=timedelta(seconds=AGENT_TOKEN_SECONDS),
    )


async def agent_context(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> tuple[dict, Claim]:
    denied = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token agente non valido o scaduto")
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM],
            options={"require_exp": True},
        )
    except JWTError as exc:
        raise denied from exc
    if (
        payload.get("act") != "agent"
        or payload.get("purpose") != "claim_collaboration"
        or not str(payload.get("sub") or "").startswith("agent:")
        or not all(payload.get(key) for key in ("owner_id", "tenant_id", "claim_id", "agent_name"))
    ):
        raise denied
    owner = await db.get(User, payload["owner_id"])
    claim = await db.get(Claim, payload["claim_id"])
    if not owner or not owner.is_active or owner.tenant_id != payload["tenant_id"]:
        raise denied
    if not claim or claim.tenant_id != payload["tenant_id"]:
        raise denied
    return payload, claim


@router.post("/delegations", status_code=status.HTTP_201_CREATED)
async def delegate_claim(
    payload: DelegationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    claim = await db.get(Claim, payload.claim_id)
    if not claim or claim.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pratica non trovata")
    name = payload.agent_name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Nome agente obbligatorio")
    return {
        "access_token": create_agent_token(current_user, claim.id, name),
        "token_type": "bearer",
        "expires_in": AGENT_TOKEN_SECONDS,
        "claim_id": claim.id,
        "capabilities": ["read_claim", "open_question"],
    }


@router.get("/claim")
async def read_delegated_claim(context: tuple[dict, Claim] = Depends(agent_context)):
    _, claim = context
    return {
        "id": claim.id,
        "external_ref": claim.external_ref,
        "numero_sinistro": claim.numero_sinistro,
        "compagnia": claim.compagnia,
        "stato_corrente": claim.stato_corrente,
        "stato_substati": claim.stato_substati or [],
        "garanzia": claim.garanzia,
        "nome_assicurato": claim.nome_assicurato,
    }


@router.post("/questions", status_code=status.HTTP_201_CREATED)
async def raise_agent_question(
    question: AgentQuestion,
    context: tuple[dict, Claim] = Depends(agent_context),
    db: AsyncSession = Depends(get_db),
):
    agent, claim = context
    description = question.description.strip()
    if not description:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Descrizione obbligatoria")
    record = await RegiaService.open_question(
        db, tenant_id=claim.tenant_id, claim_id=claim.id, job_id=None,
        question_type="agente_esterno", description=description,
        raised_level="esterno", evidence={"agent": agent["agent_name"], "details": question.evidence},
        recommendation=question.recommendation,
    )
    await db.commit()
    return {"id": record.id, "status": record.status, "claim_id": claim.id}
