"""Per-user call log (server is the single source of truth) and contact suggestions.

Every client of a user (Mac, Lite, iPad...) reads the same log, so a call received or
placed on one device - or handled while another client was offline - shows up on all of
them after the next delta sync (`updated_since`) or a `call_log_changed` SSE signal.

All queries are tenant-scoped and user-scoped: a user only sees sessions they created
or took part in; suggestions come from their own history, their tenant's colleagues,
their tenant's rubrica and the claims assigned to them.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.claim import Claim
from app.models.claim_assignment import ClaimAssignment
from app.models.communication import Call, CallParticipant, CommunicationSession
from app.models.rubrica import RubricaAgente, RubricaAgenzia, RubricaLiquidatore
from app.models.user import User

logger = logging.getLogger(__name__)

TERMINAL = {"ended", "completed", "failed", "cancelled", "expired", "missed", "rejected"}


class CallLogEntry(BaseModel):
    id: str  # session id: stable across every client of the user
    call_id: Optional[str] = None
    direction: str  # inbound | outbound  (relative to the requesting user)
    outcome: str  # ringing | active | answered | missed | handled_elsewhere | rejected | failed | ended
    is_missed: bool = False
    state: str
    destination_type: str
    transport: str
    counterpart_name: Optional[str] = None
    counterpart_number: Optional[str] = None
    answered_by_me: bool = False
    answered_by_user_id: Optional[str] = None
    answered_by_device_id: Optional[str] = None
    claim_id: Optional[str] = None
    claim_reference: Optional[str] = None
    claim_number: Optional[str] = None
    claim_status: Optional[str] = None
    insured_name: Optional[str] = None
    caller_context: Optional[dict[str, Any]] = None
    duration_seconds: Optional[int] = None
    started_at: Optional[datetime] = None
    answered_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class CallLogResponse(BaseModel):
    items: list[CallLogEntry]
    server_time: datetime  # next `updated_since` for the client
    has_more: bool = False


class ContactSuggestion(BaseModel):
    id: str
    section: str  # recent | team | rubrica | claim
    kind: str  # recent | team_member | agenzia | agente | liquidatore | claim_insured | claim_agency | ...
    display_name: str
    detail: str = ""
    raw_destination: str
    destination_type_hint: str  # internal_extension | internal_user | external_phone
    target_id: Optional[str] = None
    extension: Optional[str] = None
    claim_id: Optional[str] = None
    claim_reference: Optional[str] = None
    call_count: int = 0
    last_called_at: Optional[datetime] = None


class ContactSuggestionsResponse(BaseModel):
    items: list[ContactSuggestion]


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def build_entry(
    session: CommunicationSession,
    call: Optional[Call],
    me: User,
    claim: Optional[Claim] = None,
    counterpart_user_name: Optional[str] = None,
) -> CallLogEntry:
    direction = (call.direction if call and call.direction in {"inbound", "outbound"} else None) or (
        "outbound" if session.created_by_user_id == me.id else "inbound"
    )
    state = session.state
    answered_by_me = session.answered_by_user_id == me.id
    answered_elsewhere = bool(session.answered_by_user_id) and not answered_by_me
    was_answered = bool(session.answered_by_user_id) or bool(call and call.answered_at)
    terminal = state in TERMINAL
    if not terminal:
        outcome = "active" if state in {"active", "connecting"} else "ringing"
    elif direction == "inbound":
        if answered_by_me:
            outcome = "answered"
        elif answered_elsewhere:
            outcome = "handled_elsewhere"
        elif call and call.answered_at:
            outcome = "answered"
        else:
            outcome = "rejected" if state == "rejected" else "missed"
    else:  # outbound
        if was_answered:
            outcome = "answered"
        elif state == "failed" or (call and call.failure_reason):
            outcome = "failed"
        else:
            outcome = "ended"  # placed, nobody picked up
    if direction == "inbound":
        name = session.display_name or (call.from_value if call else None)
        number = (call.from_value if call else None) or None
    else:
        name = session.display_name or counterpart_user_name or (call.to_value if call else None)
        number = (call.to_value if call else None) or None
    updated = max(
        [t for t in (_aware(session.updated_at), _aware(call.updated_at) if call else None) if t is not None],
        default=_aware(session.created_at),
    )
    context = (session.metadata_json or {}).get("caller_context")
    return CallLogEntry(
        id=session.id,
        call_id=call.id if call else None,
        direction=direction,
        outcome=outcome,
        is_missed=outcome == "missed",
        state=state,
        destination_type=session.destination_type,
        transport=session.transport,
        counterpart_name=name,
        counterpart_number=number,
        answered_by_me=answered_by_me,
        answered_by_user_id=session.answered_by_user_id,
        answered_by_device_id=session.answered_by_device_id,
        claim_id=session.claim_id,
        claim_reference=claim.external_ref if claim else None,
        claim_number=claim.numero_sinistro if claim else None,
        claim_status=claim.stato_corrente if claim else None,
        insured_name=claim.nome_assicurato if claim else None,
        caller_context=context if isinstance(context, dict) else None,
        duration_seconds=call.duration_seconds if call else None,
        started_at=_aware(session.started_at),
        answered_at=_aware(call.answered_at) if call else None,
        ended_at=_aware(session.ended_at),
        created_at=_aware(session.created_at),
        updated_at=updated,
    )


class CallLogService:
    @staticmethod
    async def list_entries(
        db: AsyncSession,
        me: User,
        *,
        updated_since: Optional[datetime] = None,
        before: Optional[datetime] = None,
        limit: int = 100,
    ) -> CallLogResponse:
        server_time = datetime.now(timezone.utc)
        involved = select(CallParticipant.session_id).where(
            CallParticipant.tenant_id == me.tenant_id, CallParticipant.user_id == me.id
        )
        query = (
            select(CommunicationSession, Call)
            .outerjoin(Call, Call.session_id == CommunicationSession.id)
            .where(
                CommunicationSession.tenant_id == me.tenant_id,
                or_(CommunicationSession.created_by_user_id == me.id, CommunicationSession.id.in_(involved)),
            )
        )
        if updated_since is not None:
            since = _aware(updated_since)
            query = query.where(
                or_(CommunicationSession.updated_at > since, Call.updated_at > since)
            )
        if before is not None:
            query = query.where(CommunicationSession.created_at < _aware(before))
        query = query.order_by(CommunicationSession.created_at.desc()).limit(limit + 1)
        rows = (await db.execute(query)).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        seen: set[str] = set()
        unique = []
        for session, call in rows:
            if session.id not in seen:
                seen.add(session.id)
                unique.append((session, call))
        claim_ids = {s.claim_id for s, _ in unique if s.claim_id}
        claims: dict[str, Claim] = {}
        if claim_ids:
            found = await db.execute(
                select(Claim).where(Claim.tenant_id == me.tenant_id, Claim.id.in_(claim_ids))
            )
            claims = {c.id: c for c in found.scalars().all()}
        # Name of the internal counterpart for outbound calls with no display name.
        peer_ids = {
            s.id: None for s, _ in unique if s.destination_type.startswith("internal") and not s.display_name
        }
        peers: dict[str, str] = {}
        if peer_ids:
            parts = await db.execute(
                select(CallParticipant.session_id, CallParticipant.display_name).where(
                    CallParticipant.session_id.in_(list(peer_ids)),
                    CallParticipant.user_id.is_not(None),
                    CallParticipant.user_id != me.id,
                )
            )
            peers = {sid: name for sid, name in parts.all() if name}
        items = [
            build_entry(s, c, me, claims.get(s.claim_id) if s.claim_id else None, peers.get(s.id))
            for s, c in unique
        ]
        return CallLogResponse(items=items, server_time=server_time, has_more=has_more)

    @staticmethod
    async def participant_user_ids(db: AsyncSession, session_id: str) -> tuple[Optional[str], list[str]]:
        session = await db.get(CommunicationSession, session_id)
        if session is None:
            return None, []
        rows = await db.execute(
            select(CallParticipant.user_id).where(
                CallParticipant.session_id == session_id, CallParticipant.user_id.is_not(None)
            )
        )
        ids = {uid for (uid,) in rows.all() if uid}
        if session.created_by_user_id:
            ids.add(session.created_by_user_id)
        return session.tenant_id, sorted(ids)

    @staticmethod
    async def notify_changed(db: AsyncSession, session_id: str) -> None:
        """Tell every connected client of the involved users to re-sync their call log."""
        try:
            tenant_id, user_ids = await CallLogService.participant_user_ids(db, session_id)
            if not tenant_id or not user_ids:
                return
            from app.api.v1.routes_realtime import sse_manager

            await sse_manager.broadcast_to_users(tenant_id, user_ids, "call_log_changed", {"session_id": session_id})
        except Exception:
            logger.exception("call_log_changed non inviato per %s", session_id)


_DIGITS = re.compile(r"\D+")


def _key(number: str) -> str:
    return _DIGITS.sub("", number or "")[-9:]


class ContactSuggestionService:
    @staticmethod
    async def suggest(db: AsyncSession, me: User, q: str = "", limit: int = 40) -> ContactSuggestionsResponse:
        q = (q or "").strip()
        like = f"%{q}%" if q else None
        out: list[ContactSuggestion] = []
        seen: set[str] = set()

        def add(item: ContactSuggestion) -> None:
            k = f"{item.destination_type_hint}:{_key(item.raw_destination) or item.raw_destination.lower()}"
            if k in seen:
                return
            seen.add(k)
            out.append(item)

        # 1. Recents / frequents: the requesting user's own call history only.
        involved = select(CallParticipant.session_id).where(
            CallParticipant.tenant_id == me.tenant_id, CallParticipant.user_id == me.id
        )
        rows = (
            await db.execute(
                select(CommunicationSession, Call)
                .outerjoin(Call, Call.session_id == CommunicationSession.id)
                .where(
                    CommunicationSession.tenant_id == me.tenant_id,
                    or_(CommunicationSession.created_by_user_id == me.id, CommunicationSession.id.in_(involved)),
                )
                .order_by(CommunicationSession.created_at.desc())
                .limit(300)
            )
        ).all()
        stats: dict[str, dict[str, Any]] = {}
        for session, call in rows:
            if not call:
                continue
            outbound = (call.direction == "outbound") or session.created_by_user_id == me.id
            number = (call.to_value if outbound else call.from_value) or ""
            if not number:
                continue
            slot = stats.setdefault(
                _key(number) or number,
                {"number": number, "name": session.display_name, "count": 0, "last": session.created_at,
                 "internal": session.destination_type.startswith("internal"), "claim": session.claim_id},
            )
            slot["count"] += 1
            if not slot["name"] and session.display_name:
                slot["name"] = session.display_name
        ranked = sorted(stats.values(), key=lambda s: (-s["count"], -(_aware(s["last"]).timestamp() if s["last"] else 0)))
        for s in ranked:
            name = s["name"] or s["number"]
            if q and q.lower() not in (name or "").lower() and q not in s["number"]:
                continue
            add(ContactSuggestion(
                id=f"recent:{_key(s['number']) or s['number']}", section="recent", kind="recent",
                display_name=name, detail=s["number"], raw_destination=s["number"],
                destination_type_hint="internal_extension" if s["internal"] and len(s["number"]) <= 4 else "external_phone",
                call_count=s["count"], last_called_at=_aware(s["last"]), claim_id=s["claim"],
            ))
            if len([i for i in out if i.section == "recent"]) >= 8:
                break

        # 2. Colleagues of the same tenant (never other tenants, never self).
        users_q = select(User).where(
            User.tenant_id == me.tenant_id, User.id != me.id, User.is_active.is_(True)
        )
        if like:
            users_q = users_q.where(or_(User.full_name.ilike(like), User.extension_number.ilike(like)))
        for user in (await db.execute(users_q.order_by(User.full_name).limit(30))).scalars().all():
            ext = user.extension_number if user.extension_enabled else None
            add(ContactSuggestion(
                id=f"user:{user.id}", section="team", kind="team_member", display_name=user.full_name,
                detail=f"Interno {ext}" if ext else "Collega", raw_destination=ext or user.id,
                destination_type_hint="internal_extension" if ext else "internal_user",
                target_id=user.id, extension=ext,
            ))

        # 3. Tenant rubrica: agencies, agents, adjusters with a phone number.
        def matches(*vals: Optional[str]) -> bool:
            return not q or any(q.lower() in (v or "").lower() for v in vals)

        agenzie = (await db.execute(
            select(RubricaAgenzia).where(
                RubricaAgenzia.tenant_id == me.tenant_id, RubricaAgenzia.is_active.is_(True),
                RubricaAgenzia.telefono.is_not(None),
            ).limit(300)
        )).scalars().all()
        agenzia_names = {a.id: a.nome for a in agenzie}
        for a in agenzie:
            if matches(a.nome, a.citta, a.compagnia, a.telefono):
                add(ContactSuggestion(
                    id=f"agenzia:{a.id}", section="rubrica", kind="agenzia", display_name=a.nome,
                    detail=" · ".join(p for p in ("Agenzia", a.compagnia, a.citta) if p),
                    raw_destination=a.telefono, destination_type_hint="external_phone", target_id=a.id,
                ))
        agenti = (await db.execute(
            select(RubricaAgente).where(
                RubricaAgente.tenant_id == me.tenant_id, RubricaAgente.is_active.is_(True),
                RubricaAgente.telefono.is_not(None),
            ).limit(300)
        )).scalars().all()
        for a in agenti:
            full = f"{a.nome} {a.cognome}".strip()
            if matches(full, a.telefono):
                add(ContactSuggestion(
                    id=f"agente:{a.id}", section="rubrica", kind="agente", display_name=full,
                    detail=" · ".join(p for p in (a.ruolo or "Agente", agenzia_names.get(a.agenzia_id)) if p),
                    raw_destination=a.telefono, destination_type_hint="external_phone", target_id=a.id,
                ))
        for liq in (await db.execute(
            select(RubricaLiquidatore).where(
                RubricaLiquidatore.tenant_id == me.tenant_id, RubricaLiquidatore.is_active.is_(True),
                RubricaLiquidatore.telefono.is_not(None),
            ).limit(300)
        )).scalars().all():
            full = f"{liq.nome or ''} {liq.cognome}".strip()
            if matches(full, liq.compagnia, liq.telefono):
                add(ContactSuggestion(
                    id=f"liquidatore:{liq.id}", section="rubrica", kind="liquidatore", display_name=full,
                    detail=" · ".join(p for p in ("Liquidatore", liq.compagnia) if p),
                    raw_destination=liq.telefono, destination_type_hint="external_phone", target_id=liq.id,
                ))

        # 4. Parties of the claims assigned to this user.
        assigned = select(ClaimAssignment.claim_id).where(
            ClaimAssignment.tenant_id == me.tenant_id,
            ClaimAssignment.assignee_user_id == me.id,
            ClaimAssignment.unassigned_at.is_(None),
        )
        claims = (await db.execute(
            select(Claim).where(Claim.tenant_id == me.tenant_id, Claim.id.in_(assigned))
            .order_by(Claim.updated_at.desc()).limit(150)
        )).scalars().all()
        for c in claims:
            ref = c.external_ref or c.numero_sinistro
            for kind, name, phone in (
                ("claim_insured", c.nome_assicurato, c.telefono_assicurato),
                ("claim_contraente", c.nome_contraente, c.telefono_contraente),
                ("claim_danneggiato", c.nome_danneggiato, c.telefono_danneggiato),
                ("claim_agency", c.agenzia, c.telefono_agenzia),
            ):
                if phone and matches(name, ref, phone):
                    label = {"claim_insured": "Assicurato", "claim_contraente": "Contraente",
                             "claim_danneggiato": "Danneggiato", "claim_agency": "Agenzia"}[kind]
                    add(ContactSuggestion(
                        id=f"{kind}:{c.id}", section="claim", kind=kind, display_name=name or label,
                        detail=f"{label} · sinistro {ref}" if ref else label, raw_destination=phone,
                        destination_type_hint="external_phone", claim_id=c.id, claim_reference=ref,
                    ))
        return ContactSuggestionsResponse(items=out[: max(1, min(limit, 120))])


__all__ = ["CallLogService", "ContactSuggestionService", "CallLogResponse", "ContactSuggestionsResponse"]
