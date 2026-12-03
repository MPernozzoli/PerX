"""Recupera i legami Gmail del tenant Chiari; senza --apply annulla tutto."""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal, engine
from app.models.email import Email, EmailClaimLink
from app.models.tenant import Tenant
from app.services.gmail_sync_service import _claim_keys, _relink_unmatched


async def run(*, apply: bool) -> None:
    # Non stampare testi mail, riferimenti o query con dati personali nei log.
    engine.echo = False
    async with AsyncSessionLocal() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == "chiari"))).scalar_one_or_none()
        if not tenant:
            raise RuntimeError("Tenant chiari non trovato")
        unlinked_query = select(func.count(Email.id)).where(
            Email.tenant_id == tenant.id,
            Email.message_id.like("gmail:%"),
            ~Email.id.in_(select(EmailClaimLink.email_id)),
        )
        before = (await db.execute(unlinked_query)).scalar_one()
        scanned = await _relink_unmatched(db, tenant.id, await _claim_keys(db, tenant.id))
        await db.flush()
        after = (await db.execute(unlinked_query)).scalar_one()
        if apply:
            await db.commit()
        else:
            await db.rollback()
        print(f"Mail esaminate: {scanned}; nuove associazioni: {before - after}; ancora senza legame: {after}.")
        print("Associazioni salvate." if apply else "Prova annullata: nessuna associazione salvata.")
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ricollega le mail Gmail Chiari ai sinistri")
    parser.add_argument("--apply", action="store_true", help="Salva i legami trovati")
    args = parser.parse_args()
    asyncio.run(run(apply=args.apply))


if __name__ == "__main__":
    main()
