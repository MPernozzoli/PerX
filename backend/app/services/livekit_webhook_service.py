"""Verified LiveKit webhook ingestion for PerX Voice.

Only this server-side boundary sees LiveKit's signing secret. It records every
delivery before mutating a call, deduplicates by webhook ID, and derives tenant
routing solely from the provisioned PerX phone-number record.
"""
from __future__ import annotations

import asyncio
import logging
import json
import time
import uuid
import weakref
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import RealtimeSessionLocal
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
ACTIVE_SIP_STATUSES = {"active", "automation"}
RINGING_SIP_STATUSES = {"dialing", "ringing"}
TERMINAL_SIP_STATUSES = {"hangup"}


_push_tasks: set[asyncio.Task] = set()
# One lock per call (room / SIP call id): webhooks of the same call are handled
# strictly one after the other, so a retry or a near-simultaneous second event
# can never create a second session (and a second ringing notification).
_call_locks: "weakref.WeakValueDictionary[str, asyncio.Lock]" = weakref.WeakValueDictionary()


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


def inbound_did_candidates(raw_did: str | None) -> set[str]:
    """Return exact E.164 candidates for DID formats emitted by LiveKit.

    Some LiveKit SIP events serialize an already-international DID without a
    leading ``+``. It must not be reinterpreted as a national Italian number
    (which would incorrectly prepend a second ``39``).
    """
    raw = (raw_did or "").strip()
    if not raw:
        return set()
    candidates: set[str | None] = set()
    international = raw.isascii() and raw.isdigit() and not raw.startswith("0")
    if international:
        candidates.add("+" + raw)
    if not (international and raw.startswith("39") and len(raw) >= 11):
        # Digits that already start with the Italian country code are never
        # re-read as a national number (that would prepend a second "39").
        candidates.add(LiveKitWebhookService._normalize_optional(raw))
    return {candidate for candidate in candidates if candidate}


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
    @staticmethod
    def _diagnostic(event: str, **fields: Any) -> None:
        """Emit provider-correlatable diagnostics without logging telephone PII."""
        logger.info(
            "perx_voice.livekit %s",
            json.dumps({"event": event, **fields}, sort_keys=True, default=str),
        )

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
        started = time.monotonic()
        key = self._call_key(payload)
        lock = None
        if key:
            lock = _call_locks.get(key)
            if lock is None:
                lock = _call_locks[key] = asyncio.Lock()
        try:
            if lock is None:
                return await self._handle(db, payload, started)
            async with lock:
                if db.get_bind().dialect.name == "postgresql":
                    # Same guarantee across instances; released at commit/rollback.
                    await db.execute(
                        text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"perx-voice-call:{key}"}
                    )
                result = await self._handle(db, payload, started)
            await self._signal_call_log(db, result)
            return result
        finally:
            elapsed_ms = round((time.monotonic() - started) * 1000)
            level = logging.WARNING if elapsed_ms > 1500 else logging.INFO
            logger.log(
                level,
                "perx_voice.livekit %s",
                json.dumps({"event": "webhook_handled", "event_type": payload.get("event"),
                            "event_id": payload.get("id"), "elapsed_ms": elapsed_ms}),
            )

    @staticmethod
    async def _signal_call_log(db: AsyncSession, result: dict[str, Any]) -> None:
        """Every client of the involved users re-syncs its call log (best effort)."""
        session_id = result.get("session_id") if isinstance(result, dict) else None
        if not session_id:
            return
        try:
            from app.services.call_log_service import CallLogService
            await CallLogService.notify_changed(db, session_id)
        except Exception:  # never let a signal fail the webhook
            logger.warning("call_log_changed signal skipped", exc_info=True)

    @staticmethod
    def _call_key(payload: dict[str, Any]) -> str | None:
        room = str((payload.get("room") or {}).get("name") or "")
        if room:
            return room
        sip = sip_participant_from_payload(payload)
        return (sip.sip_call_id_full or sip.sip_call_id) if sip else None

    async def _resolve_caller_best_effort(self, db: AsyncSession, tenant_id: str, phone: str | None):
        """Caller/claim lookup is enrichment: it must never delay or fail the ring.

        Runs inside a SAVEPOINT with a short server-side statement_timeout, so a
        slow or failing lookup rolls back only itself and the call is shown with
        the bare number. The timeout is then restored for the remaining statements.
        """
        budget_ms = max(50, int(settings.VOICE_CALLER_LOOKUP_TIMEOUT_MS))
        postgres = db.get_bind().dialect.name == "postgresql"
        try:
            async with db.begin_nested():
                if postgres:
                    await db.execute(text(f"SET LOCAL statement_timeout = {budget_ms}"))
                context = await CommunicationContactResolver().resolve_caller(
                    db, tenant_id=tenant_id, phone_number=phone
                )
                if postgres:
                    restore = int(settings.DB_REALTIME_STATEMENT_TIMEOUT_MS)
                    await db.execute(text(f"SET LOCAL statement_timeout = {restore}"))
                return context
        except Exception as exc:
            logger.warning("perx_voice.livekit caller lookup skipped (%s): %s", type(exc).__name__, exc)
            return None

    async def _handle(self, db: AsyncSession, payload: dict[str, Any], started: float) -> dict[str, Any]:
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
        room_name = str((payload.get("room") or {}).get("name") or "")
        self._diagnostic(
            "webhook_received",
            event_id=event_id,
            event_type=event_type,
            room_name=room_name or None,
            participant_identity=sip.identity if sip else (payload.get("participant") or {}).get("identity"),
            participant_kind=(payload.get("participant") or {}).get("kind"),
            participant_state=(payload.get("participant") or {}).get("state"),
            disconnect_reason=(payload.get("participant") or {}).get("disconnect_reason"),
            track_type=(payload.get("track") or {}).get("type"),
            track_source=(payload.get("track") or {}).get("source"),
            room_participants=(payload.get("room") or {}).get("num_participants"),
            sip_call_id=sip.sip_call_id if sip else None,
            sip_call_id_full=sip.sip_call_id_full if sip else None,
            sip_status=sip.status if sip else None,
            trunk_id=sip.trunk_id if sip else None,
        )
        event = ProviderWebhookEvent(
            id=str(uuid.uuid4()),
            tenant_id=None,
            provider="livekit",
            provider_event_id=event_id,
            event_type=event_type,
            signature_valid=True,
            normalized_payload_json={"room": room_name or None, "sip": sip.attrs if sip else None},
            raw_payload_json=payload,
            processed_at=datetime.now(timezone.utc),
        )
        db.add(event)

        # A room_finished webhook does not necessarily carry the departing SIP
        # participant. Resolve it by the PerX-owned room before the SIP-only
        # fast path below.
        if event_type == "room_finished":
            session = await self._find_session_by_room(db, room_name)
            if session:
                await self._finish_session(db, session, "ended")
                event.tenant_id = session.tenant_id
            await db.commit()
            return {"status": "ended" if session else "ignored", "event_id": event_id,
                    **({"session_id": session.id} if session else {})}

        if sip is None:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "not_sip"}

        if event_type in {"participant_left", "participant_connection_aborted"}:
            session = await self._find_session(db, sip, payload)
            if session:
                await self._finish_session(db, session, f"sip_{event_type}")
                event.tenant_id = session.tenant_id
            await db.commit()
            return {"status": "ended" if session else "ignored", "event_id": event_id,
                    **({"session_id": session.id} if session else {})}

        # An outbound call has already been persisted before CreateSIPParticipant.
        existing_session = await self._find_session(db, sip, payload)
        if existing_session is not None:
            await self._update_existing_call(db, existing_session, sip, event_type=event_type)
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

        if not room_name:
            await db.commit()
            return {"status": "ignored", "event_id": event_id, "reason": "missing_room"}
        caller = normalize_sip_caller(sip.remote_phone_number)
        caller_context = await self._resolve_caller_best_effort(db, number.tenant_id, caller)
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
        self._diagnostic(
            "inbound_ringing_created",
            event_id=event_id,
            session_id=session.id,
            call_id=call.id,
            room_name=room_name,
            sip_call_id=sip.sip_call_id,
            sip_call_id_full=sip.sip_call_id_full,
            sip_status=sip.status,
            trunk_id=sip.trunk_id,
        )
        self._diagnostic("inbound_ringing_committed_ms", event_id=event_id, session_id=session.id,
                         elapsed_ms=round((time.monotonic() - started) * 1000))
        await self._notify_assignee(session, call, assignee)
        return {"status": "ringing", "event_id": event_id, "session_id": session.id, "call_id": call.id}

    async def _inbound_number(self, db: AsyncSession, sip: SIPParticipant) -> PhoneNumber | None:
        if not sip.trunk_phone_number or not sip.trunk_id:
            return None
        # Match candidate representations only on the signed inbound trunk.
        candidates = inbound_did_candidates(sip.trunk_phone_number)
        if not candidates:
            return None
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
            ).order_by(CommunicationSession.created_at).limit(1)
        )).scalars().first()

    async def _find_session(
        self, db: AsyncSession, sip: SIPParticipant, payload: dict[str, Any]
    ) -> CommunicationSession | None:
        room_name = str((payload.get("room") or {}).get("name") or "")
        # LiveKit participant identities are scoped to a room. Repeat callers
        # can reuse the same identity in a distinct inbound call.
        if room_name:
            found = await self._find_session_by_room(db, room_name)
            if found is not None:
                return found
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

    async def _update_existing_call(
        self,
        db: AsyncSession,
        session: CommunicationSession,
        sip: SIPParticipant,
        *,
        event_type: str,
    ) -> None:
        if session.state in TERMINAL_STATES:
            return
        call = (await db.execute(select(Call).where(Call.session_id == session.id).limit(1))).scalar_one_or_none()
        if call is None:
            return
        previous_session_state = session.state
        previous_call_state = call.state
        call.livekit_sip_call_id = sip.sip_call_id or call.livekit_sip_call_id
        call.livekit_sip_call_id_full = sip.sip_call_id_full or call.livekit_sip_call_id_full
        call.livekit_participant_identity = sip.identity or call.livekit_participant_identity
        now = datetime.now(timezone.utc)
        metadata = session.metadata_json or {}
        metadata["last_livekit_sip"] = {
            "event_type": event_type,
            "status": sip.status,
            "call_id": sip.sip_call_id,
            "call_id_full": sip.sip_call_id_full,
            "trunk_id": sip.trunk_id,
            "room_name": call.livekit_room_name,
            "at": now.isoformat(),
        }
        session.metadata_json = metadata

        if sip.status in TERMINAL_SIP_STATUSES:
            await self._finish_session(db, session, "sip_hangup")
        elif sip.status in RINGING_SIP_STATUSES:
            if call.direction == "outbound":
                call.state = sip.status
                session.state = sip.status
            elif session.state == "ringing":
                call.state = sip.status
        elif sip.status in ACTIVE_SIP_STATUSES:
            if call.direction == "outbound":
                call.state = "active"
                session.state = "active"
                call.answered_at = call.answered_at or now
            elif session.answered_by_user_id:
                # This is the actual PSTN answer: LiveKit documents the
                # transition after the SIP participant subscribes to remote
                # audio. It is intentionally later than PerX's answer lease.
                call.state = "active"
                session.state = "active"
                call.answered_at = call.answered_at or now

        self._append_log(
            db,
            session,
            call,
            "livekit.sip.updated",
            sip.status or "unknown",
            {
                "event_type": event_type,
                "previous_session_state": previous_session_state,
                "previous_call_state": previous_call_state,
                "current_session_state": session.state,
                "current_call_state": call.state,
                "sip": sip.attrs,
            },
        )
        self._diagnostic(
            "sip_state_observed",
            event_type=event_type,
            session_id=session.id,
            call_id=call.id,
            room_name=call.livekit_room_name,
            sip_status=sip.status,
            sip_call_id=sip.sip_call_id,
            sip_call_id_full=sip.sip_call_id_full,
            previous_session_state=previous_session_state,
            current_session_state=session.state,
        )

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
            elif not call.failure_reason:
                # Do not translate provider-internal codes without a verified
                # mapping; retain the observed LiveKit terminal signal only.
                call.failure_reason = f"livekit_{state}"
        self._append_log(db, session, call, "livekit.sip.ended", state, {})
        self._diagnostic(
            "sip_terminated",
            session_id=session.id,
            call_id=call.id if call else None,
            room_name=session.livekit_room_name,
            terminal_signal=state,
        )

    async def _notify_assignee(self, session: CommunicationSession, call: Call, assignee: User) -> None:
        """Fan out the ring. SSE is in-memory and immediate; the APNs VoIP push
        runs in its own task and session so Apple latency never holds the webhook
        response or a database connection."""
        session_id, tenant_id = session.id, session.tenant_id
        try:
            from app.api.v1.routes_realtime import sse_manager
            await sse_manager.broadcast_to_users(
                tenant_id,
                [assignee.id],
                "incoming_call",
                {
                    "session_id": session_id,
                    "caller_name": session.display_name or "Chiamata in arrivo",
                    "caller_handle": call.from_value or "",
                    "has_video": False,
                    "claim_id": session.claim_id,
                },
            )
        except Exception as exc:
            logger.warning("PerX Voice SSE dispatch failed for %s: %s", session_id, exc)
        task = asyncio.create_task(self._push_incoming_call(session_id), name=f"voip-push-{session_id}")
        _push_tasks.add(task)
        task.add_done_callback(_push_tasks.discard)

    @staticmethod
    async def _push_incoming_call(session_id: str) -> None:
        try:
            from app.services.push_notifier import notify_incoming_call
            async with RealtimeSessionLocal() as db:
                await asyncio.wait_for(notify_incoming_call(db, session_id), timeout=15)
        except Exception as exc:  # Notification failure must never reject a live call.
            logger.warning("PerX Voice push dispatch failed for %s: %s", session_id, exc)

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
