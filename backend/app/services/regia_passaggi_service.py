"""Passaggi di una pratica sul database: lettura, scrittura, gate delle fasi, avvio dello scarico."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.regia_invariants import OPEN_JOB_STATUSES
from app.domain.regia_passaggi import (
    CHIUSURA,
    PASSAGGI,
    SCARICO,
    PassaggioError,
    avanzamento,
    blocchi,
    da_fare,
    imposta,
    inizializza,
    normalizza,
    tracciati,
)
from app.models.claim import Claim
from app.models.process_job import ProcessJob
from app.models.regia import ClaimEstimateRevision, ClaimWorkflow
from app.models.tenant import Tenant


class PassaggiService:
    @staticmethod
    async def _workflow(db: AsyncSession, claim: Claim) -> ClaimWorkflow:
        workflow = await db.get(ClaimWorkflow, claim.id)
        if workflow is None:
            workflow = ClaimWorkflow(claim_id=claim.id, tenant_id=claim.tenant_id)
            db.add(workflow)
            await db.flush()
        return workflow

    @staticmethod
    async def _claim(db: AsyncSession, tenant_id: str, claim_id: str) -> Claim:
        from app.services.regia_service import RegiaError

        claim = await db.get(Claim, claim_id)
        if claim is None or claim.tenant_id != tenant_id:
            raise RegiaError("Pratica non trovata")
        return claim

    @staticmethod
    async def _ha_stima(db: AsyncSession, claim_id: str) -> bool:
        total = (
            await db.execute(
                select(func.count()).select_from(ClaimEstimateRevision).where(ClaimEstimateRevision.claim_id == claim_id)
            )
        ).scalar_one()
        return total > 0

    @staticmethod
    async def verifica(db: AsyncSession, claim: Claim, azione: str) -> None:
        """Solleva RegiaError se un passaggio precedente manca: la fase non si salta."""
        from app.services.regia_service import RegiaError

        workflow = await db.get(ClaimWorkflow, claim.id)
        passaggi = workflow.passages_json if workflow else None
        # La stima si cerca solo dove serve (invio dell'atto) e solo per pratiche seguite dai passaggi.
        ha_stima = await PassaggiService._ha_stima(db, claim.id) if azione == "invio_atto" and tracciati(passaggi) else False
        motivi = blocchi(azione, passaggi, ha_stima=ha_stima)
        if motivi:
            raise RegiaError("Non ancora possibile — " + "; ".join(motivi))

    @staticmethod
    async def leggi(db: AsyncSession, *, tenant_id: str, claim_id: str) -> dict[str, Any]:
        claim = await PassaggiService._claim(db, tenant_id, claim_id)
        workflow = await db.get(ClaimWorkflow, claim.id)
        grezzi = workflow.passages_json if workflow else None
        job = (
            await db.execute(
                select(ProcessJob)
                .where(
                    ProcessJob.tenant_id == tenant_id,
                    ProcessJob.claim_id == claim.id,
                    ProcessJob.phase.is_not(None),
                    ProcessJob.status.in_(tuple(OPEN_JOB_STATUSES)),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        ha_stima = await PassaggiService._ha_stima(db, claim.id)
        attuale = normalizza(grezzi)
        return {
            "claim_id": claim.id,
            "tracciata": tracciati(grezzi),
            "passaggi": [
                {"id": pid, "etichetta": etichetta, **attuale[pid]} for pid, etichetta in PASSAGGI
            ],
            "da_fare": da_fare(grezzi, [pid for pid, _ in PASSAGGI]),
            "avanzamento": avanzamento(
                grezzi,
                lavoro_tipo=job.job_type if job else None,
                lavoro_stato=job.status if job else None,
                ha_stima=ha_stima,
            ),
        }

    @staticmethod
    async def imposta(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str,
        passaggio: str,
        stato: str,
        chi: str,
        nota: str | None = None,
    ) -> dict[str, Any]:
        from app.services.regia_service import RegiaError

        claim = await PassaggiService._claim(db, tenant_id, claim_id)
        workflow = await PassaggiService._workflow(db, claim)
        try:
            nuovi, cambiato = imposta(
                workflow.passages_json if tracciati(workflow.passages_json) else inizializza(workflow.passages_json),
                passaggio,
                stato,
                chi=chi,
                nota=nota,
            )
        except PassaggioError as exc:
            raise RegiaError(str(exc)) from exc
        if cambiato:
            workflow.passages_json = nuovi
            await db.flush()
            # Lo scarico ha prodotto qualcosa (o è completo): la pratica passa subito agli agenti locali.
            if stato in ("pronto", "parziale") and passaggio in SCARICO:
                from app.services.regia_proattivita_service import ProattivitaService

                await ProattivitaService.plan_work(db, tenant_id=tenant_id, claim_id=claim.id, max_jobs=1)
        return {"cambiato": cambiato, **await PassaggiService.leggi(db, tenant_id=tenant_id, claim_id=claim_id)}

    @staticmethod
    async def avvia_scarico(db: AsyncSession, *, tenant_id: str, claim_id: str) -> ProcessJob | None:
        """Pratica nuova dall'estensione: passaggi a zero e richiesta di scarico nella coda unica di Chrome.

        Solo per gli studi col profilo Chiari (l'estensione è il loro unico punto d'ingresso).
        Idempotente: con lo scarico già pronto, o già richiesto, non fa nulla.
        """
        from app.domain.tenant_capabilities import WORKFLOW_CHIARI, workflow_profile
        from app.services.regia_service import RegiaError, RegiaService

        tenant = await db.get(Tenant, tenant_id)
        if tenant is None or workflow_profile(tenant.settings_json) != WORKFLOW_CHIARI:
            return None
        claim = await PassaggiService._claim(db, tenant_id, claim_id)
        workflow = await PassaggiService._workflow(db, claim)
        workflow.passages_json = inizializza(workflow.passages_json)
        await db.flush()
        if all(normalizza(workflow.passages_json)[pid]["stato"] == "pronto" for pid in SCARICO):
            return None
        key = f"scarica_sinistro:{tenant_id}:{claim.id}"
        if (await db.execute(select(ProcessJob.id).where(ProcessJob.idempotency_key == key))).first() is not None:
            return None
        try:
            return await RegiaService.enqueue_job(
                db,
                tenant_id=tenant_id,
                claim_id=claim.id,
                job_type="scarica_sinistro",
                phase="nuovo_incarico",
                resource="chrome",
                created_by_user_id=None,
                input_json={"passi": list(SCARICO)},
                idempotency_key=key,
            )
        except RegiaError:
            return None

    @staticmethod
    def chiusura_completa(passaggi: Any) -> bool:
        return not blocchi("chiusura", passaggi) and tracciati(passaggi) and all(
            normalizza(passaggi)[pid]["stato"] == "pronto" for pid in CHIUSURA
        )
