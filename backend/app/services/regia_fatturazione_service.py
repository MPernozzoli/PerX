"""Fatturazione per pratica chiusa: override del perito e fatturato del mese."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.chiari_fatturazione import importo_pratica, override_valido, riepilogo
from app.models.claim import Claim
from app.models.regia import ClaimEstimateRevision
from app.models.tenant import Tenant

CHIAVE = "fatturazione"


class FatturazioneService:
    @staticmethod
    async def _impostazioni(db: AsyncSession, tenant_id: str) -> Any:
        tenant = await db.get(Tenant, tenant_id)
        settings = tenant.settings_json if tenant and isinstance(tenant.settings_json, dict) else {}
        return settings.get(CHIAVE)

    @staticmethod
    async def _motivo_negativa(db: AsyncSession, claim_id: str) -> str | None:
        revisione = (
            await db.execute(
                select(ClaimEstimateRevision)
                .where(ClaimEstimateRevision.claim_id == claim_id)
                .order_by(ClaimEstimateRevision.revision_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        dati = revisione.input_json if revisione and isinstance(revisione.input_json, dict) else {}
        selezione = dati.get("selezione_allegati")
        return selezione.get("motivo_negativa") if isinstance(selezione, dict) else None

    @staticmethod
    def _override(claim: Claim) -> Any:
        meta = claim.metadata_json if isinstance(claim.metadata_json, dict) else {}
        return meta.get(CHIAVE)

    @staticmethod
    async def pratica(db: AsyncSession, *, tenant_id: str, claim_id: str) -> dict[str, Any]:
        from app.services.regia_service import RegiaError

        claim = await db.get(Claim, claim_id)
        if claim is None or claim.tenant_id != tenant_id:
            raise RegiaError("Pratica non trovata")
        motivo = await FatturazioneService._motivo_negativa(db, claim.id)
        override = FatturazioneService._override(claim)
        importo, fuori = importo_pratica(
            override=override, motivo_negativa=motivo, impostazioni=await FatturazioneService._impostazioni(db, tenant_id)
        )
        return {"claim_id": claim.id, "importo": float(importo), "fuori_standard": fuori, "override": override}

    @staticmethod
    async def imposta(
        db: AsyncSession, *, tenant_id: str, claim_id: str, importo: Any, motivo: str | None, chi: str
    ) -> dict[str, Any]:
        from app.services.regia_service import RegiaError

        claim = await db.get(Claim, claim_id)
        if claim is None or claim.tenant_id != tenant_id:
            raise RegiaError("Pratica non trovata")
        try:
            voce = override_valido(importo, motivo, chi)
        except ValueError as exc:
            raise RegiaError(str(exc)) from exc
        meta = dict(claim.metadata_json) if isinstance(claim.metadata_json, dict) else {}
        meta[CHIAVE] = voce
        claim.metadata_json = meta
        await db.flush()
        return await FatturazioneService.pratica(db, tenant_id=tenant_id, claim_id=claim_id)

    @staticmethod
    async def rimuovi(db: AsyncSession, *, tenant_id: str, claim_id: str) -> dict[str, Any]:
        from app.services.regia_service import RegiaError

        claim = await db.get(Claim, claim_id)
        if claim is None or claim.tenant_id != tenant_id:
            raise RegiaError("Pratica non trovata")
        meta = dict(claim.metadata_json) if isinstance(claim.metadata_json, dict) else {}
        meta.pop(CHIAVE, None)
        claim.metadata_json = meta
        await db.flush()
        return await FatturazioneService.pratica(db, tenant_id=tenant_id, claim_id=claim_id)

    @staticmethod
    async def mese(db: AsyncSession, *, tenant_id: str, anno: int | None = None, mese: int | None = None) -> dict[str, Any]:
        """Fatturato delle pratiche chiuse nel mese (default: quello corrente, in UTC)."""
        ora = datetime.now(timezone.utc)
        anno, mese = anno or ora.year, mese or ora.month
        inizio = datetime(anno, mese, 1, tzinfo=timezone.utc)
        fine = datetime(anno + (mese == 12), 1 if mese == 12 else mese + 1, 1, tzinfo=timezone.utc)
        claims = (
            await db.execute(
                select(Claim).where(Claim.tenant_id == tenant_id, Claim.closed_at >= inizio, Claim.closed_at < fine)
            )
        ).scalars().all()
        voci = [
            {
                "override": FatturazioneService._override(c),
                "motivo_negativa": await FatturazioneService._motivo_negativa(db, c.id),
            }
            for c in claims
        ]
        return {"anno": anno, "mese": mese, **riepilogo(voci, await FatturazioneService._impostazioni(db, tenant_id))}
