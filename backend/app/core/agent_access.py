"""Chi sta chiamando la Regia: il perito oppure un worker/agente che lavora per lui.

Il perito entra con la sessione di sempre (Supabase o JWT PerX). Il worker sul Mac e gli
agenti usano un *token agente*: JWT PerX a breve durata con `act=agent`, ottenuto da
`POST /auth/agent-token` con la sessione del perito. Le route umane lo rifiutano
(`get_current_user`), le route della Regia lo accettano solo dove il codice lo dice, e le
decisioni del perito (approvare, scegliere lo stato, forzare un importo, rispondere a una
Questione, confermare una regola, registrare un IBAN firmato) restano riservate alla sessione
del perito tramite `require_perito`.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, status
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_active_user,
    get_current_user,
    oauth2_scheme,
)
from app.models.user import User

WORKER_PURPOSE = "regia_worker"
WORKER_TOKEN_SECONDS = 3600
DEFAULT_WORKER_NAME = "Worker Mac"


@dataclass(frozen=True)
class RegiaActor:
    user: User
    is_agent: bool = False
    agent_name: str | None = None


def create_worker_token(user: User, agent_name: str | None = None) -> str:
    """Token per il worker della Regia: non è una sessione del perito."""
    return create_access_token(
        data={
            "sub": f"agent:{uuid.uuid4()}",
            "act": "agent",
            "purpose": WORKER_PURPOSE,
            "owner_id": user.id,
            "tenant_id": user.tenant_id,
            "agent_name": (agent_name or DEFAULT_WORKER_NAME).strip()[:80] or DEFAULT_WORKER_NAME,
        },
        expires_delta=timedelta(seconds=WORKER_TOKEN_SECONDS),
    )


def _agent_claims(token: str) -> dict | None:
    """Claim del token se è un token agente firmato da PerX, altrimenti None."""
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM], options={"require_exp": True}
        )
    except JWTError:
        return None
    return payload if payload.get("act") == "agent" else None


async def get_regia_actor(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> RegiaActor:
    """Perito o worker. Un token agente di altro scopo (es. la delega su una pratica) non basta."""
    claims = _agent_claims(token)
    if claims is None:
        return RegiaActor(user=await get_current_active_user(await get_current_user(token=token, db=db)))
    denied = HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token agente non valido per la Regia")
    if (
        claims.get("purpose") != WORKER_PURPOSE
        or not str(claims.get("sub") or "").startswith("agent:")
        or not claims.get("owner_id")
        or not claims.get("tenant_id")
    ):
        raise denied
    owner = await db.get(User, claims["owner_id"])
    if owner is None or not owner.is_active or owner.tenant_id != claims["tenant_id"]:
        raise denied
    return RegiaActor(user=owner, is_agent=True, agent_name=claims.get("agent_name"))


async def require_perito(user: User = Depends(get_current_active_user)) -> User:
    """Solo la sessione del perito. I token agente sono già respinti da `get_current_user`."""
    return user
