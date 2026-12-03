"""PerX Voice PSTN boundary: LiveKit SIP is the only telecom adapter.

DIDWW is deliberately not called from this service. Its SIP credentials and
transport configuration live in the already-provisioned LiveKit trunks; PerX
keeps only opaque trunk IDs associated with an authorized PerX phone number.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.communication import Call, PhoneNumber
from app.models.user import User

try:  # Kept lazy-compatible with developer installations before `pip install -r`.
    from livekit import api as livekit_api
except ImportError:  # pragma: no cover - production has the pinned dependency.
    livekit_api = None


E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")
logger = logging.getLogger(__name__)


def _diagnostic(event: str, **fields: object) -> None:
    """Log correlatable SIP lifecycle data without telephone numbers/secrets."""
    logger.info("perx_voice.pstn %s", json.dumps({"event": event, **fields}, sort_keys=True, default=str))


class PSTNError(RuntimeError):
    """Base error that is safe to return as a client-visible request failure."""


class PSTNConfigurationError(PSTNError):
    """A tenant/user has no usable PerX Voice number."""


class PSTNDestinationError(PSTNError):
    """The supplied telephone destination violates PerX Voice policy."""


class PSTNProviderError(PSTNError):
    """LiveKit rejected or could not start a SIP participant."""


def normalize_phone_number(value: str, *, default_region: str | None = None) -> str:
    """Return a strict E.164 number without losing Italy's leading area-code zero.

    The MVP intentionally accepts national notation only for the configured
    default region. This avoids silently guessing a country for arbitrary
    international-looking input while still supporting the common Italian
    ``02 12345678`` form.
    """
    compact = re.sub(r"[\s().-]", "", value or "")
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if not compact.startswith("+"):
        region = (default_region or settings.PSTN_DEFAULT_REGION).upper()
        if region != "IT":
            raise PSTNDestinationError("Inserisci il numero in formato internazionale E.164.")
        compact = "+39" + compact
    if not E164_RE.fullmatch(compact):
        raise PSTNDestinationError("Il numero telefonico non è valido.")
    return compact


def destination_is_allowed(e164: str) -> bool:
    """MVP anti-frode: outbound internazionale is opt-in at server level."""
    return settings.PSTN_ALLOW_INTERNATIONAL or e164.startswith("+39")


@dataclass(frozen=True)
class SIPParticipantResult:
    participant_identity: str
    sip_call_id: str | None
    sip_call_id_full: str | None


class PerXVoicePSTNService:
    async def default_outbound_number(self, db: AsyncSession, user: User) -> PhoneNumber:
        result = await db.execute(
            select(PhoneNumber)
            .where(
                PhoneNumber.tenant_id == user.tenant_id,
                PhoneNumber.assigned_user_id == user.id,
                PhoneNumber.is_active == True,  # noqa: E712 - SQLAlchemy predicate
                PhoneNumber.outbound_enabled == True,  # noqa: E712
                PhoneNumber.caller_id_enabled == True,  # noqa: E712
                PhoneNumber.outbound_livekit_trunk_id.is_not(None),
            )
            .order_by(PhoneNumber.is_primary.desc(), PhoneNumber.created_at.asc())
            .limit(1)
        )
        number = result.scalar_one_or_none()
        if number is None:
            raise PSTNConfigurationError("Nessuna numerazione PSTN abilitata per questo utente.")
        return number

    async def originate(
        self,
        *,
        phone_number: PhoneNumber,
        call: Call,
        destination: str,
        room_name: str,
        user: User,
    ) -> SIPParticipantResult:
        if livekit_api is None:
            raise PSTNConfigurationError("SDK server LiveKit non installato sul backend.")
        if not settings.LIVEKIT_URL or not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
            raise PSTNConfigurationError("LiveKit non è configurato sul backend.")
        if not phone_number.outbound_livekit_trunk_id:
            raise PSTNConfigurationError("Alla numerazione manca il trunk LiveKit outbound.")

        identity = f"pstn:{call.id}"
        request = livekit_api.CreateSIPParticipantRequest(
            sip_trunk_id=phone_number.outbound_livekit_trunk_id,
            sip_call_to=destination,
            sip_number=phone_number.e164,
            room_name=room_name,
            participant_identity=identity,
            participant_name=destination,
            participant_metadata=json.dumps(
                {"tenant_id": call.tenant_id, "call_id": call.id, "source": "perx_voice"},
                separators=(",", ":"),
            ),
            wait_until_answered=False,
        )
        _diagnostic(
            "outbound_originate_requested",
            call_id=call.id,
            room_name=room_name,
            trunk_id=phone_number.outbound_livekit_trunk_id,
            participant_identity=identity,
        )
        try:
            async with livekit_api.LiveKitAPI(
                url=settings.LIVEKIT_URL,
                api_key=settings.LIVEKIT_API_KEY,
                api_secret=settings.LIVEKIT_API_SECRET,
            ) as client:
                participant = await client.sip.create_sip_participant(request)
        except Exception as exc:  # SDK exposes several transport/SIP exception types.
            _diagnostic(
                "outbound_originate_failed",
                call_id=call.id,
                room_name=room_name,
                exception_type=type(exc).__name__,
            )
            raise PSTNProviderError("LiveKit non ha potuto avviare la chiamata PSTN.") from exc

        # Field names are stable in the LiveKit protocol, but getattr preserves
        # forward compatibility with an SDK that omits optional call IDs.
        result = SIPParticipantResult(
            participant_identity=getattr(participant, "participant_identity", None) or identity,
            sip_call_id=getattr(participant, "sip_call_id", None) or None,
            sip_call_id_full=getattr(participant, "sip_call_id_full", None) or None,
        )
        _diagnostic(
            "outbound_originate_accepted",
            call_id=call.id,
            room_name=room_name,
            participant_identity=result.participant_identity,
            sip_call_id=result.sip_call_id,
            sip_call_id_full=result.sip_call_id_full,
        )
        return result

    async def hangup(self, *, room_name: str | None, participant_identity: str) -> dict[str, str]:
        """Terminate the SIP participant when a PerX caller presses Hang up."""
        if not room_name:
            raise PSTNConfigurationError("Alla chiamata manca la stanza LiveKit.")
        if livekit_api is None or not settings.LIVEKIT_URL or not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
            raise PSTNConfigurationError("LiveKit non è configurato sul backend.")
        try:
            async with livekit_api.LiveKitAPI(
                url=settings.LIVEKIT_URL,
                api_key=settings.LIVEKIT_API_KEY,
                api_secret=settings.LIVEKIT_API_SECRET,
            ) as client:
                await client.room.remove_participant(
                    livekit_api.RoomParticipantIdentity(room=room_name, identity=participant_identity)
                )
        except Exception as exc:
            _diagnostic(
                "sip_hangup_failed",
                room_name=room_name,
                participant_identity=participant_identity,
                exception_type=type(exc).__name__,
            )
            raise PSTNProviderError("LiveKit non ha potuto terminare la chiamata PSTN.") from exc
        _diagnostic(
            "sip_hangup_requested",
            room_name=room_name,
            participant_identity=participant_identity,
        )
        return {"type": "livekit_sip_hangup_requested", "participant_identity": participant_identity}
