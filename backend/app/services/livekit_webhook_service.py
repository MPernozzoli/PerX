"""Verified LiveKit webhook ingestion for PerX Voice.

Only this server-side boundary sees LiveKit's signing secret. It records every
delivery before mutating a call, deduplicates by webhook ID, and derives tenant
routing solely from the provisioned PerX phone-number record.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.communication import Call, CallLog, CallParticipant, CommunicationSession, PhoneNumber, ProviderWebhookEvent
from app.models.user import User
from app.services.communication_contact_resolver import CommunicationContactResolver
from app.services.pstn_service import PSTNDestinationError, normalize_phone_number

try:
    from livekit import api as livekit_api
except ImportError:  # pragma: no cover - raised as a clean configuration error at the endpoint.
    livekit_api = None


logger = logging.getLogger(__name__)
TERMINAL_STATES = {"ended", "completed", "failed", "cancelled", "expired", "missed"}


class LiveKitWebhookError(RuntimeError):
    pass


def normalize_sip_caller(value: str | None) -> str | None:
    """LiveKit's SIP caller can contain international digits without a plus."""
    if not value:
        return None
    caller = value.strip()
    if caller.isascii() and caller.isdigit() and not caller.startswith("0"):
        caller = "+" + caller
    try:
        return normalize_phone_number(caller)
    except PSTNDestinationError:
        return None


@dataclass(frozen=True)
class SIPParticipant:
    identity: str | None
    attrs: dict[str, str]

    @property
    def trunk_id(self) -> str | None:
        return self.attrs.get("sip.trunkID")

    @property
    def trunk_phone_number(self) -> str | None:
        return self.attrs.get("sip.trunkPhoneNumber")

    @property
    def remote_phone_number(self) -> str | None:
        return self.attrs.get("sip.phoneNumber")

    @property
    def sip_call_id(self) -> str | None:
        return self.attrs.get("sip.callID")

    @property
    def sip_call_id_full(self) -> str | None:
        return self.attrs.get("sip.callIDFull")

    @property
    def status(self) -> str | None:
        return self.attrs.get("sip.callStatus")

    @property
    def is_inbound(self) -> bool:
        return bool(self.attrs.get("sip.ruleID"))


def sip_participant_from_payload(payload: dict[str, Any]) -> SIPParticipant | None:
    participant = payload.get("participant") or {}
    if not isinstance(participant, dict):
        return None
    kind = str(participant.get("kind") or "").lower()
    attributes = participant.get("attributes") or {}
    if not isinstance(attributes, dict):
        return None
    attrs = {str(key): str(value) for key, value in attributes.items()}
    if kind not in {"sip", "participant_kind_sip", "4"} and "sip.callID" not in attrs:
        return None
    return SIPParticipant(identity=participant.get("identity") or None, attrs=attrs)


class LiveKitWebhookService:
    def verify_and_decode(self, body: bytes, authorization: str | None) -> dict[str, Any]:
        if livekit_api is None:
            raise LiveKitWebhookError("SDK server LiveKit non installato sul backend.")
        if not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
            raise LiveKitWebhookError("LiveKit non è configurato sul backend.")
        if not authorization:
            raise LiveKitWebhookError("Firma webhook LiveKit assente.")
        try:
            from google.protobuf.json_format import MessageToDict

            receiver = livekit_api.WebhookReceiver(
                livekit_api.TokenVerifier(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
            )
            event = receiver.receive(body.decode("utf-8"), authorization)
        except Exception as exc:
            raise LiveKitWebhookError("Firma webhook LiveKit non valida.") from exc
        return MessageToDict(event, preserving_proto_field_name=True)

    async def handle(self, db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
        event_id = str(payload.get("id") or "")
        event_type = str(payload.get("event") or "unknown")
        if not event_id:
            raise LiveKitWebhookError("Webhook LiveKit senza identificativo evento.")

        existing = await db.execute(
            select(ProviderWebhookEvent).where(
                ProviderWebhookEvent.provider == "livekit",
                ProviderWebhookEvent.provider_event_id == event_id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            return {"status": "duplicate", "event_id": event_id}

        sip = sip_participant_from_payload(payload)
        event = ProviderWebhookEvent(
            id=str(uuid.uuid4()),
            tenant_id=None,
            provider="livekit",
            provider_event_id=event_id,
            event_type=event_type,
            signature_valid=True,
            normalized_payload_json={"room": (payload.get("room") or {}).get("name"), "sip": sip.attrs if sip else None},
            raw_payload_json=payload,
            processed_at=datetime.now(timezone.utc),
        )
        db.add(event)

        # A room_finished webhook does not necessarily carry the departing SIP
        # participant. Resolve it by the PerX-owned room before the SIP-only
        # fast path below.
        if event_type == "room_finished":
            room_name = str((payload.get("room") or {}).get("name") or "")
            session = await self._find_session_by_room(db, room_name)
            if session:
                await self._finish_session(db, session, "ended")
                event.tenant_id = session.tenant_id
            await db.commit()
            return {"status": "ended" if session else "ignored", "event_id": event_id}

        if sip is None:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "not_sip"}

        if event_type in {"participant_left", "participant_connection_aborted"}:
            session = await self._find_session(db, sip, payload)
            if session:
                await self._finish_session(db, session, sip.status or "ended")
                event.tenant_id = session.tenant_id
            await db.commit()
            return {"status": "ended" if session else "ignored", "event_id": event_id}

        # An outbound call has already been persisted before CreateSIPParticipant.
        existing_session = await self._find_session(db, sip, payload)
        if existing_session is not None:
            await self._update_existing_call(db, existing_session, sip)
            event.tenant_id = existing_session.tenant_id
            await db.commit()
            return {"status": "updated", "event_id": event_id, "session_id": existing_session.id}

        if not sip.is_inbound:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "unknown_non_inbound_sip"}

        number = await self._inbound_number(db, sip)
        if number is None:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "unprovisioned_number_or_trunk"}
        if not number.assigned_user_id:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "number_without_assignee"}

        assignee = await db.get(User, number.assigned_user_id)
        if assignee is None or assignee.tenant_id != number.tenant_id or not assignee.is_active:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "inactive_assignee"}

        room_name = str((payload.get("room") or {}).get("name") or "")
        if not room_name:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "missing_room"}
        caller = normalize_sip_caller(sip.remote_phone_number)
        caller_context = await CommunicationContactResolver().resolve_caller(
            db, tenant_id=number.tenant_id, phone_number=caller
        )
        now = datetime.now(timezone.utc)
        session = CommunicationSession(
            id=str(uuid.uuid4()),
            tenant_id=number.tenant_id,
            created_by_user_id=None,
            destination_type="external_phone",
            transport="livekit",
            state="ringing",
            display_name=caller_context.display_name if caller_context else caller or "Numero privato",
            livekit_room_name=room_name,
            external_provider="didww",
            provider_session_id=sip.sip_call_id_full or sip.sip_call_id,
            metadata_json={
                "caller_context": caller_context.model_dump(mode="json") if caller_context else None,
                "livekit_sip_attributes": sip.attrs,
                "phone_number_id": number.id,
            },
            started_at=now,
        )
        call = Call(
            id=str(uuid.uuid4()),
            tenant_id=number.tenant_id,
            session_id=session.id,
            phone_number_id=number.id,
            direction="inbound",
            state="ringing",
            from_value=caller,
            to_value=number.e164,
            caller_id=caller,
            provider="didww",
            provider_call_id=sip.sip_call_id_full or sip.sip_call_id,
            livekit_room_name=room_name,
            livekit_sip_call_id=sip.sip_call_id,
            livekit_sip_call_id_full=sip.sip_call_id_full,
            livekit_participant_identity=sip.identity,
            ring_started_at=now,
            started_at=now,
        )
        db.add(session)
        await db.flush()
        db.add(call)
        await db.flush()
        db.add_all([
            CallParticipant(
                id=str(uuid.uuid4()),
                tenant_id=number.tenant_id,
                session_id=session.id,
                call_id=call.id,
                participant_type="sip",
                display_name=caller_context.display_name if caller_context else caller,
                phone_number=caller,
                livekit_identity=sip.identity,
                role="caller",
                metadata_json={"sip": sip.attrs},
            ),
            CallParticipant(
                id=str(uuid.uuid4()),
                tenant_id=number.tenant_id,
                session_id=session.id,
                call_id=call.id,
                participant_type="internal_user",
                user_id=assignee.id,
                display_name=assignee.full_name or assignee.email,
                livekit_identity=f"user:{assignee.id}",
                role="callee",
            ),
        ])
        db.add(CallLog(
            id=str(uuid.uuid4()),
            tenant_id=number.tenant_id,
            session_id=session.id,
            call_id=call.id,
            event_type="livekit.sip.inbound_detected",
            state="ringing",
            payload_json={"event_id": event_id, "room": room_name, "sip": sip.attrs},
        ))
        event.tenant_id = number.tenant_id
        await db.commit()
        await self._notify_assignee(db, session, call, assignee)
        return {"status": "ringing", "event_id": event_id, "session_id": session.id, "call_id": call.id}

    async def _inbound_number(self, db: AsyncSession, sip: SIPParticipant) -> PhoneNumber | None:
        raw_did = (sip.trunk_phone_number or "").strip()
        if not raw_did or not sip.trunk_id:
            return None
        # LiveKit may send the DID as international digits without the '+'.
        # Match both representations only against numbers on the signed trunk.
        candidates = {self._normalize_optional(raw_did)}
        if raw_did.isascii() and raw_did.isdigit() and not raw_did.startswith("0"):
            candidates.add("+" + raw_did)
        statement = select(PhoneNumber).where(
            PhoneNumber.e164.in_(candidates),
            PhoneNumber.inbound_livekit_trunk_id == sip.trunk_id,
            PhoneNumber.is_active == True,  # noqa: E712
            PhoneNumber.inbound_enabled == True,  # noqa: E712
        )
        numbers = (await db.execute(statement.limit(2))).scalars().all()
        return numbers[0] if len(numbers) == 1 else None

    async def _find_session_by_room(self, db: AsyncSession, room_name: str) -> CommunicationSession | None:
        if not room_name:
            return None
        return (await db.execute(
            select(CommunicationSession).where(
                CommunicationSession.livekit_room_name == room_name,
                CommunicationSession.external_provider == "didww",
            )
        )).scalar_one_or_none()

    async def _find_session(
        self, db: AsyncSession, sip: SIPParticipant, payload: dict[str, Any]
    ) -> CommunicationSession | None:
        room_name = str((payload.get("room") or {}).get("name") or "")
        # LiveKit participant identities are scoped to a room. Repeat callers
        # can reuse the same identity in a distinct inbound call.
        if room_name:
            return await self._find_session_by_room(db, room_name)
        filters = []
        if sip.sip_call_id_full:
            filters.append(Call.livekit_sip_call_id_full == sip.sip_call_id_full)
        if sip.sip_call_id:
            filters.append(Call.livekit_sip_call_id == sip.sip_call_id)
        if not filters:
            return None
        result = await db.execute(
            select(CommunicationSession)
            .join(Call, Call.session_id == CommunicationSession.id)
            .where(CommunicationSession.external_provider == "didww", or_(*filters))
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _update_existing_call(self, db: AsyncSession, session: CommunicationSession, sip: SIPParticipant) -> None:
        if session.state in TERMINAL_STATES:
            return
        call = (await db.execute(select(Call).where(Call.session_id == session.id).limit(1))).scalar_one_or_none()
        if call is None:
            return
        call.livekit_sip_call_id = sip.sip_call_id or call.livekit_sip_call_id
        call.livekit_sip_call_id_full = sip.sip_call_id_full or call.livekit_sip_call_id_full
        call.livekit_participant_identity = sip.identity or call.livekit_participant_identity
        if sip.status in {"dialing", "ringing", "automation", "active"}:
            call.state = sip.status
            if sip.status == "active" and call.answered_at is None:
                call.answered_at = datetime.now(timezone.utc)
            # For inbound, a SIP status is not proof the PerX user answered.
            if call.direction == "outbound" and sip.status == "active":
                session.state = "active"
        self._append_log(db, session, call, "livekit.sip.updated", sip.status or "unknown", {"sip": sip.attrs})

    async def _finish_session(self, db: AsyncSession, session: CommunicationSession, state: str) -> None:
        now = datetime.now(timezone.utc)
        call = (await db.execute(select(Call).where(Call.session_id == session.id).limit(1))).scalar_one_or_none()
        if session.state not in TERMINAL_STATES:
            session.state = "ended"
            session.ended_at = now
        if call and call.state not in TERMINAL_STATES:
            call.state = "ended"
            call.completed_at = now
            if call.answered_at:
                call.duration_seconds = max(0, int((now - call.answered_at).total_seconds()))
        self._append_log(db, session, call, "livekit.sip.ended", state, {})

    async def _notify_assignee(self, db: AsyncSession, session: CommunicationSession, call: Call, assignee: User) -> None:
        try:
            from app.services.push_notifier import notify_incoming_call
            await notify_incoming_call(db, session.id)
        except Exception as exc:  # Notification failure must never reject a live call.
            logger.warning("PerX Voice push dispatch failed for %s: %s", session.id, exc)
        try:
            from app.api.v1.routes_realtime import sse_manager
            await sse_manager.broadcast_to_users(
                session.tenant_id,
                [assignee.id],
                "incoming_call",
                {
                    "session_id": session.id,
                    "caller_name": session.display_name or "Chiamata in arrivo",
                    "caller_handle": call.from_value or "",
                    "has_video": False,
                    "claim_id": session.claim_id,
                },
            )
        except Exception as exc:
            logger.warning("PerX Voice SSE dispatch failed for %s: %s", session.id, exc)

    @staticmethod
    def _normalize_optional(value: str | None) -> str | None:
        if not value:
            return None
        try:
            return normalize_phone_number(value)
        except Exception:
            return value.strip() or None

    @staticmethod
    def _append_log(
        db: AsyncSession, session: CommunicationSession, call: Call | None, event_type: str, state: str, payload: dict
    ) -> None:
        db.add(CallLog(
            id=str(uuid.uuid4()),
            tenant_id=session.tenant_id,
            session_id=session.id,
            call_id=call.id if call else None,
            event_type=event_type,
            state=state,
            payload_json=payload,
        ))
