"""Idempotently associate Chiari's DID with LiveKit trunk IDs.

This script never creates or edits DIDWW/LiveKit resources and never accepts
their credentials. It merely stores opaque trunk IDs against the tenant's
existing PerX user and DID after migration 045 has run.

Example (read-only by default):
    python scripts/provision_chiari_voice.py \
      --user-email perito@studio.example --number +390212345678 \
      --inbound-livekit-trunk-id ST_inbound \
      --outbound-livekit-trunk-id ST_outbound

Apply the mapping:
    python scripts/provision_chiari_voice.py \
      --user-email perito@studio.example --number +390212345678 \
      --inbound-livekit-trunk-id ST_inbound \
      --outbound-livekit-trunk-id ST_outbound --apply
"""
from __future__ import annotations

import argparse
import asyncio
import json
import ssl
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings




def _connection_params() -> tuple[str, dict]:
    url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1)
    parsed = urlsplit(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    ssl_mode = query.pop("ssl", None) or query.pop("sslmode", None)
    normalized = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
    if not ssl_mode or ssl_mode.lower() in {"false", "disable"}:
        return normalized, {}
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return normalized, {"ssl": context}


def _e164(value: str) -> str:
    number = value.strip().replace(" ", "")
    if not number.startswith("+") or not number[1:].isdigit() or not 8 <= len(number) <= 16:
        raise ValueError("Il DID deve essere un numero E.164, ad esempio +390212345678.")
    return number


async def _apply(args: argparse.Namespace) -> str:
    now = datetime.now(timezone.utc)
    dsn, connect_kwargs = _connection_params()
    conn = await asyncpg.connect(dsn, **connect_kwargs)
    try:
        async with conn.transaction():
            tenant = await conn.fetchrow("SELECT id FROM tenants WHERE slug = $1", args.tenant_slug)
            if tenant is None:
                raise RuntimeError(f"Tenant non trovato: {args.tenant_slug}")
            tenant_id = tenant["id"]
            user = await conn.fetchrow(
                "SELECT id FROM users WHERE tenant_id = $1 AND lower(email) = $2 AND is_active = true",
                tenant_id,
                args.user_email.lower(),
            )
            if user is None:
                raise RuntimeError(f"Utente attivo non trovato nel tenant: {args.user_email}")
            user_id = user["id"]
            number_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"perx:voice:{tenant_id}:{args.number}"))
            routing = json.dumps({
                "inbound_livekit_trunk_id": args.inbound_livekit_trunk_id,
                "outbound_livekit_trunk_id": args.outbound_livekit_trunk_id,
                "provisioning": "backend/scripts/provision_chiari_voice.py",
            })
            metadata = json.dumps({"didww_managed_in_livekit": True, "voice_mvp": True})
            phone_id = await conn.fetchval(
                """
                INSERT INTO communication_phone_numbers (
                    id, tenant_id, e164, display_name, provider, provider_number_id,
                    owner_type, owner_id, assigned_user_id, caller_id_enabled,
                    inbound_enabled, outbound_enabled, is_active, is_primary,
                    inbound_livekit_trunk_id, outbound_livekit_trunk_id,
                    routing_config_json, metadata_json, created_at, updated_at
                )
                VALUES (
                    $1, $2, $3, $4, 'didww', NULL,
                    'user', $5, $5, true,
                    true, true, true, true,
                    $6, $7, $8::json, $9::json, $10, $10
                )
                ON CONFLICT (tenant_id, e164) DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    provider = EXCLUDED.provider,
                    owner_type = EXCLUDED.owner_type,
                    owner_id = EXCLUDED.owner_id,
                    assigned_user_id = EXCLUDED.assigned_user_id,
                    caller_id_enabled = true,
                    inbound_enabled = true,
                    outbound_enabled = true,
                    is_active = true,
                    is_primary = true,
                    inbound_livekit_trunk_id = EXCLUDED.inbound_livekit_trunk_id,
                    outbound_livekit_trunk_id = EXCLUDED.outbound_livekit_trunk_id,
                    routing_config_json = EXCLUDED.routing_config_json,
                    metadata_json = EXCLUDED.metadata_json,
                    updated_at = EXCLUDED.updated_at
                RETURNING id
                """,
                number_id,
                tenant_id,
                args.number,
                args.display_name,
                user_id,
                args.inbound_livekit_trunk_id,
                args.outbound_livekit_trunk_id,
                routing,
                metadata,
                now,
            )
            return str(phone_id)
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Provisiona l'associazione PerX Voice per Chiari")
    parser.add_argument("--tenant-slug", default="chiari")
    parser.add_argument("--user-email", required=True, help="Email del perito già presente nel tenant")
    parser.add_argument("--number", required=True, help="Numero E.164 acquistato, ad esempio +390212345678")
    parser.add_argument("--display-name", default="Chiari — linea PerX")
    parser.add_argument("--inbound-livekit-trunk-id", required=True)
    parser.add_argument("--outbound-livekit-trunk-id", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        args.number = _e164(args.number)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if not args.inbound_livekit_trunk_id.strip() or not args.outbound_livekit_trunk_id.strip():
        raise SystemExit("Entrambi gli ID trunk LiveKit sono obbligatori.")
    preview = {
        "tenant_slug": args.tenant_slug,
        "user_email": args.user_email.lower(),
        "number": args.number,
        "provider": "didww_via_livekit",
        "inbound_livekit_trunk_id": args.inbound_livekit_trunk_id,
        "outbound_livekit_trunk_id": args.outbound_livekit_trunk_id,
    }
    print(json.dumps(preview, ensure_ascii=False))
    if not args.apply:
        print("Prova a vuoto: nessuna scrittura. Per salvare l'associazione aggiungi --apply.")
        return
    phone_id = asyncio.run(_apply(args))
    print(f"Numerazione PerX Voice pronta (communication_phone_numbers.id={phone_id}).")


if __name__ == "__main__":
    main()
