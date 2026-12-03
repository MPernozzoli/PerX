"""Operazioni della Regia. L'approvazione di una revisione esiste solo qui."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.chiari_stima import hash_economico, liquidabile_di, workflow_reclaim
from app.domain.regia_invariants import (
    EXECUTION_PHASES,
    META_STATES,
    OPEN_JOB_STATUSES,
    beneficiario_e_contraente,
    iban_richiede_questione,
    liquidabile_consentito,
    same_economy,
)
from app.domain.regia_scala import (
    COMPITI,
    ESITI_FASE,
    LEASE_SECONDS,
    controllo_l0,
    esito_fase,
    istruzioni,
    livello,
    risorsa_libera,
)
from app.domain.chiari_states import CHIARI_TO_PERX, perx_state
from app.models.claim import Claim
from app.models.process_job import ProcessJob
from app.models.regia import (
    ClaimAtto,
    ClaimEstimateRevision,
    ClaimGroup,
    ClaimGroupMember,
    ClaimQuestion,
    ClaimWorkflow,
    TenantClaimState,
    TenantRule,
)
from app.models.tenant import Tenant
from app.models.user import User
from app.services.regia_proattivita_service import ControlloFallito, ProattivitaService

COMPITI_PROATTIVI = frozenset(
    {"classifica_mail", "classifica_documento", "verifica_atto_firmato", "bozza_perizia"}
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class RegiaError(ValueError):
    pass


class RegiaService:
    @staticmethod
    async def list_states(db: AsyncSession, tenant_id: str) -> list[TenantClaimState]:
        result = await db.execute(
            select(TenantClaimState)
            .where(TenantClaimState.tenant_id == tenant_id, TenantClaimState.active.is_(True))
            .order_by(TenantClaimState.sort_order.asc())
        )
        return list(result.scalars().all())

    @staticmethod
    async def set_state(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str,
        code: str,
        source: str,
        job_id: str | None = None,
    ) -> Claim:
        claim = await _claim(db, tenant_id, claim_id)
        state = await _state(db, tenant_id, code)
        if state.is_meta or code in META_STATES:
            raise RegiaError("Questo stato si mostra solo mentre un lavoro è in corso")
        workflow = await _workflow(db, claim)
        if source != "perito":
            job = await _open_job(db, tenant_id, claim_id, job_id)
            if job is None:
                raise RegiaError("Un agente cambia stato solo dentro un lavoro aperto")
            if (
                workflow.manual_state_at
                and job.started_at
                and workflow.manual_state_at >= job.started_at
            ):
                raise RegiaError("Il perito ha scelto lo stato dopo l'inizio del lavoro")
        if code == "CHIUSO" and source != "perito":
            from app.services.regia_passaggi_service import PassaggiService

            await PassaggiService.verifica(db, claim, "chiusura")
        _write_state(claim, workflow, code)
        if code == "CHIUSO" and claim.closed_at is None:
            claim.closed_at = _now()
        if source == "perito":
            workflow.manual_state_code = code
            workflow.manual_state_at = _now()
        await db.flush()
        return claim

    @staticmethod
    async def save_revision(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str,
        revision_number: int,
        input_json: dict,
        calculation_json: dict,
        amount_exception_reason: str | None = None,
    ) -> ClaimEstimateRevision:
        claim = await _claim(db, tenant_id, claim_id)
        existing = (
            await db.execute(
                select(ClaimEstimateRevision).where(
                    ClaimEstimateRevision.claim_id == claim.id,
                    ClaimEstimateRevision.revision_number == revision_number,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise RegiaError("Revisione già presente")
        previous = (
            await db.execute(
                select(ClaimEstimateRevision)
                .where(ClaimEstimateRevision.claim_id == claim.id)
                .order_by(ClaimEstimateRevision.revision_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        economic = hash_economico(calculation_json)
        liquidabile = liquidabile_di(calculation_json)
        if liquidabile is None:
            raise RegiaError("Il calcolo non ha un liquidabile")
        proposed = await _max_proposed_amount(db, claim.id)
        if not liquidabile_consentito(liquidabile, proposed, amount_exception_reason):
            raise RegiaError("Il liquidabile è inferiore a un importo già proposto")
        revision = ClaimEstimateRevision(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            claim_id=claim.id,
            revision_number=revision_number,
            input_json=input_json,
            calculation_json=calculation_json,
            calculation_hash=calculation_json.get("hash_calcolo"),
            economic_hash=economic,
            liquidabile=liquidabile,
            amount_exception_reason=(amount_exception_reason or "").strip() or None,
        )
        if previous and previous.approved_at and same_economy(previous.economic_hash, economic):
            revision.approved_at = previous.approved_at
            revision.approved_by_user_id = previous.approved_by_user_id
            revision.inherited_from_revision_id = previous.id
        if previous and previous.superseded_at is None:
            previous.superseded_at = _now()
        db.add(revision)
        selezione = (calculation_json.get("selezione_allegati") or {}) if isinstance(calculation_json, dict) else {}
        workflow = workflow_reclaim(
            liquidabile,
            esito=str(selezione.get("esito") or ""),
            reclaim_over=bool(selezione.get("reclaim_over")),
            reclaim_assente=bool(selezione.get("reclaim_assente")),
        )
        profile = await _workflow(db, claim)
        profile.reclaim_model = workflow["reclaim"]["modello"]
        await db.flush()
        return revision

    @staticmethod
    async def list_revisions(db: AsyncSession, tenant_id: str, claim_id: str) -> list[ClaimEstimateRevision]:
        claim = await _claim(db, tenant_id, claim_id)
        result = await db.execute(
            select(ClaimEstimateRevision)
            .where(ClaimEstimateRevision.claim_id == claim.id)
            .order_by(ClaimEstimateRevision.revision_number.desc())
        )
        return list(result.scalars().all())

    @staticmethod
    async def approve_revision(
        db: AsyncSession,
        *,
        tenant_id: str,
        revision_id: str,
        user: User,
    ) -> ClaimEstimateRevision:
        revision = await _revision(db, tenant_id, revision_id)
        if revision.approved_at is not None:
            return revision
        # Vale solo l'ultima stima: una revisione già sostituita non si approva più.
        latest = (
            await db.execute(
                select(func.max(ClaimEstimateRevision.revision_number)).where(
                    ClaimEstimateRevision.claim_id == revision.claim_id
                )
            )
        ).scalar_one_or_none()
        if revision.superseded_at is not None or (latest is not None and revision.revision_number < latest):
            raise RegiaError("Revisione superata: va approvata l'ultima stima")
        revision.approved_at = _now()
        revision.approved_by_user_id = user.id
        revision.inherited_from_revision_id = None
        await db.flush()
        return revision

    @staticmethod
    async def open_question(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str | None,
        job_id: str | None,
        question_type: str,
        description: str,
        raised_level: str | None = None,
        evidence: dict | list | None = None,
        options: list | None = None,
        recommendation: str | None = None,
    ) -> ClaimQuestion:
        if claim_id:
            await _claim(db, tenant_id, claim_id)
        question = ClaimQuestion(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            claim_id=claim_id,
            job_id=job_id,
            question_type=question_type,
            raised_level=raised_level,
            description=description.strip(),
            evidence_json=evidence,
            options_json=options,
            recommendation=recommendation,
            status="aperta",
        )
        db.add(question)
        await db.flush()
        return question

    @staticmethod
    async def answer_question(
        db: AsyncSession,
        *,
        tenant_id: str,
        question_id: str,
        user: User,
        answer_text: str,
        scope: str,
    ) -> tuple[ClaimQuestion, TenantRule | None]:
        if scope not in {"pratica", "sempre"}:
            raise RegiaError("La risposta vale per questa pratica o per sempre")
        question = (
            await db.execute(
                select(ClaimQuestion).where(
                    ClaimQuestion.id == question_id,
                    ClaimQuestion.tenant_id == tenant_id,
                )
            )
        ).scalar_one_or_none()
        if question is None:
            raise RegiaError("Questione non trovata")
        if question.status != "aperta":
            raise RegiaError("Questione già chiusa")
        question.answer_text = answer_text.strip()
        question.answer_scope = scope
        question.answered_by_user_id = user.id
        question.answered_at = _now()
        question.status = "risposta"
        rule = None
        if scope == "sempre":
            rule = TenantRule(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                body=answer_text.strip(),
                rule_type="istruzione",
                scope="tenant",
                author="perito",
                origin_claim_ref=None,
                status="proposta",
                version=1,
            )
            question.outcome = "regola_proposta"
            db.add(rule)
        else:
            question.outcome = "solo_pratica"
        await db.flush()
        return question, rule

    @staticmethod
    async def confirm_rule(db: AsyncSession, *, tenant_id: str, rule_id: str) -> TenantRule:
        rule = (
            await db.execute(select(TenantRule).where(TenantRule.id == rule_id, TenantRule.tenant_id == tenant_id))
        ).scalar_one_or_none()
        if rule is None:
            raise RegiaError("Regola non trovata")
        if rule.status == "attiva":
            return rule
        rule.status = "attiva"
        await db.flush()
        return rule

    @staticmethod
    async def register_signed_iban(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str,
        iban: str,
        beneficiary: str | None,
        amount: Decimal | None = None,
    ) -> tuple[ClaimAtto | None, ClaimQuestion | None]:
        claim = await _claim(db, tenant_id, claim_id)
        previous = (
            await db.execute(
                select(ClaimAtto)
                .where(ClaimAtto.claim_id == claim.id, ClaimAtto.iban.is_not(None))
                .order_by(ClaimAtto.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        holder = claim.nome_contraente or claim.nome_assicurato
        question_type = iban_richiede_questione(
            iban_precedente=previous.iban if previous else None,
            iban_nuovo=iban,
            beneficiario_e_intestatario=beneficiario_e_contraente(beneficiary, holder),
        )
        if question_type:
            question = await RegiaService.open_question(
                db,
                tenant_id=tenant_id,
                claim_id=claim.id,
                job_id=None,
                question_type=question_type,
                description="L'IBAN dell'atto firmato va verificato dal perito.",
                raised_level="L1",
                evidence={"iban": iban, "beneficiario": beneficiary},
                recommendation="Tieni l'IBAN solo se è dell'intestatario e il mod-97 torna.",
            )
            return None, question
        atto = ClaimAtto(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            claim_id=claim.id,
            kind="firmato",
            amount=amount,
            signed_at=_now(),
            iban="".join(iban.split()).upper(),
            iban_verified=True,
            beneficiary=beneficiary,
        )
        db.add(atto)
        await db.flush()
        return atto, None

    @staticmethod
    async def enqueue_job(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str,
        job_type: str,
        phase: str,
        resource: str,
        created_by_user_id: str | None,
        input_json: dict | None = None,
        model_level: str | None = None,
        idempotency_key: str | None = None,
    ) -> ProcessJob:
        claim = await _claim(db, tenant_id, claim_id)
        open_job = (
            await db.execute(
                select(ProcessJob).where(
                    ProcessJob.tenant_id == tenant_id,
                    ProcessJob.claim_id == claim.id,
                    ProcessJob.phase.is_not(None),
                    ProcessJob.status.in_(tuple(OPEN_JOB_STATUSES)),
                )
            )
        ).scalar_one_or_none()
        if open_job is not None:
            raise RegiaError("C'è già un lavoro aperto su questa pratica")
        if phase in EXECUTION_PHASES:
            await _assert_group_approved(db, tenant_id, claim.id)
        if job_type == "bozza_perizia":
            from app.services.regia_passaggi_service import PassaggiService

            await PassaggiService.verifica(db, claim, "stima")
        spec = COMPITI.get(job_type)
        if spec and not model_level:
            model_level = spec["start"]
        job = ProcessJob(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            claim_id=claim.id,
            created_by_user_id=created_by_user_id,
            job_type=job_type,
            status="pending",
            input_json=input_json or {},
            phase=phase,
            resource=resource,
            model_level=model_level,
            idempotency_key=idempotency_key,
        )
        db.add(job)
        await db.flush()
        return job

    @staticmethod
    async def lease_next(
        db: AsyncSession,
        *,
        tenant_id: str,
        worker_id: str,
        mac_idle: bool = False,
        supported_job_types: list[str] | None = None,
        supported_model_levels: list[str] | None = None,
        supported_resources: list[str] | None = None,
    ) -> ProcessJob | None:
        now = _now()
        # Un solo lease alla volta per studio: il conteggio delle risorse occupate e la scelta
        # del lavoro vedono lo stesso stato, quindi «un solo Chrome» vale anche con più worker.
        # Il lock dura fino al commit della richiesta, ed è valido anche dietro PgBouncer.
        await _serialize_leases(db, tenant_id)
        expired = (
            await db.execute(
                select(ProcessJob).where(
                    ProcessJob.tenant_id == tenant_id,
                    ProcessJob.status == "processing",
                    ProcessJob.phase.is_not(None),
                    ProcessJob.lease_expires_at.is_not(None),
                    ProcessJob.lease_expires_at < now,
                )
            )
        ).scalars().all()
        for stale in expired:
            stale.status = "pending"
            stale.lease_owner = None
            stale.lease_expires_at = None
        if expired:
            await db.flush()
        busy_rows = (
            await db.execute(
                select(ProcessJob.resource).where(
                    ProcessJob.tenant_id == tenant_id,
                    ProcessJob.status == "processing",
                    ProcessJob.phase.is_not(None),
                )
            )
        ).all()
        busy: dict[str, int] = {}
        for (resource,) in busy_rows:
            key = resource or ""
            busy[key] = busy.get(key, 0) + 1
        query = select(ProcessJob).where(
            ProcessJob.tenant_id == tenant_id,
            ProcessJob.status == "pending",
            ProcessJob.phase.is_not(None),
            ProcessJob.available_at <= now,
        )
        # Il worker dichiara cosa sa fare: i lavori che non può eseguire non entrano nemmeno
        # nella selezione (e non occupano le prime posizioni).
        if supported_job_types is not None:
            query = query.where(ProcessJob.job_type.in_(supported_job_types))
        if supported_model_levels is not None:
            query = query.where(func.coalesce(ProcessJob.model_level, "L0").in_(supported_model_levels))
        if supported_resources is not None:
            query = query.where(func.coalesce(ProcessJob.resource, "nessuna").in_(supported_resources))
        pending = (
            await db.execute(
                query.order_by(ProcessJob.priority.desc(), ProcessJob.created_at.asc()).limit(LEASE_SCAN_LIMIT)
            )
        ).scalars().all()
        from app.services.regia_portali_service import PortaliService

        tenant: Tenant | None = None
        tenant_letto = False
        attese: list[tuple[ProcessJob, list[str]]] = []
        job = None
        for item in pending:
            if not risorsa_libera(item.resource, busy.get(item.resource or "", 0), mac_libero=mac_idle):
                continue
            # Sessioni dei portali, pausa e modalità della coda: valgono per i lavori Chrome.
            if item.resource == "chrome" and not tenant_letto:
                tenant, tenant_letto = await db.get(Tenant, tenant_id), True
            ammesso, manca = PortaliService.ammette(tenant, item) if tenant else (True, [])
            if not ammesso:
                if manca:
                    attese.append((item, manca))
                continue
            job = item
            break
        if job is None:
            # Un login mancante non è un errore: la pratica aspetta e il perito viene avvisato.
            if attese:
                await PortaliService.segnala_attesa(db, tenant, attese[0][0], attese[0][1])
            return None
        if not job.model_level and job.job_type in COMPITI:
            job.model_level = livello(job.job_type, job.retry_count, sale=job.retry_count > 0)
        job.status = "processing"
        job.lease_owner = worker_id
        job.started_at = job.started_at or now
        job.last_heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        await db.flush()
        return job

    @staticmethod
    async def heartbeat(db: AsyncSession, *, tenant_id: str, job_id: str, worker_id: str) -> ProcessJob:
        job = await _owned_job(db, tenant_id, job_id, worker_id)
        now = _now()
        job.last_heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
        await db.flush()
        return job

    @staticmethod
    async def report_esito(
        db: AsyncSession,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        ok: bool,
        output: dict | None,
        model_level: str | None,
        duration_ms: int | None,
        cost_amount: Decimal | None,
        error: str | None,
        rinviato: bool,
    ) -> ProcessJob:
        job = await _owned_job(db, tenant_id, job_id, worker_id)
        now = _now()
        if model_level:
            job.model_level = model_level
        if duration_ms is not None:
            job.duration_ms = duration_ms
        if cost_amount is not None:
            job.cost_amount = cost_amount
        payload = output or {}
        if rinviato:
            job.status = "pending"
            job.lease_owner = None
            job.lease_expires_at = None
            job.available_at = now + timedelta(minutes=5)
            job.last_error = error or "modello non disponibile"
            await db.flush()
            return job
        if not ok and job.resource == "chrome":
            from app.services.regia_portali_service import PortaliService

            if await PortaliService.sessione_scaduta(db, job, error):
                # Sessione scaduta: il lavoro torna in coda senza consumare un tentativo.
                job.status = "pending"
                job.lease_owner = None
                job.lease_expires_at = None
                job.available_at = now + timedelta(minutes=1)
                job.last_error = error
                await db.flush()
                return job
        compito = job.job_type if job.job_type in COMPITI else ""
        passed = ok and (not compito or controllo_l0(compito, payload))
        if passed and job.job_type in COMPITI_PROATTIVI:
            try:
                payload = await ProattivitaService.apply_outcome(db, job, payload)
            except ControlloFallito as exc:
                passed, error = False, str(exc)
        if passed:
            job.status = "completed"
            job.outcome = job.outcome if job.outcome in set(ESITI_FASE.values()) | {"ATTO_PRONTO"} else "ok"
            job.result_json = payload
            job.completed_at = now
            job.last_error = None
            await db.flush()
            if job.outcome in set(ESITI_FASE.values()) or job.outcome == "ATTO_PRONTO":
                await _apply_review_state(db, job)
            # Il prossimo lavoro della pratica (la classificazione apre la bozza, l'atto la verifica).
            if job.claim_id and (job.job_type in COMPITI_PROATTIVI or job.job_type == "scarica_sinistro"):
                await ProattivitaService.plan_work(db, tenant_id=tenant_id, claim_id=job.claim_id, max_jobs=1)
            return job
        job.retry_count += 1
        job.last_error = error or "controllo non superato"
        successivo = livello(compito, job.retry_count, sale=True) if compito else None
        if successivo is None:
            job.status = "failed"
            job.completed_at = now
            job.lease_owner = None
            if job.job_type == "classifica_mail":
                # Mail che il modello non riesce a classificare: resta com'è, ma la UI deve dirlo.
                # Niente Questione: non è una decisione da prendere, è un'indicazione.
                job.outcome = "non_classificata"
                await db.flush()
                return job
            job.outcome = ESITI_FASE.get(job.phase or "", "fallito")
            await RegiaService.open_question(
                db,
                tenant_id=tenant_id,
                claim_id=job.claim_id,
                job_id=job.id,
                question_type="tentativi_esauriti",
                description=job.last_error,
                raised_level=job.model_level,
                evidence=payload or None,
                recommendation="Il lavoro non è riuscito da solo. Decide il perito.",
            )
            await _apply_review_state(db, job)
            await db.flush()
            return job
        job.status = "pending"
        job.model_level = successivo
        job.lease_owner = None
        job.lease_expires_at = None
        job.available_at = now
        await db.flush()
        return job

    @staticmethod
    async def istruzioni_compito(db: AsyncSession, tenant_id: str, compito: str) -> dict:
        if compito not in COMPITI:
            raise RegiaError("Compito sconosciuto")
        rules = (
            await db.execute(
                select(TenantRule.body).where(
                    TenantRule.tenant_id == tenant_id,
                    TenantRule.status == "attiva",
                    TenantRule.rule_type == "istruzione",
                )
            )
        ).scalars().all()
        spec = COMPITI[compito]
        return {
            "task": compito,
            "level": spec["start"],
            "resource": spec["resource"],
            "instructions": istruzioni(list(rules)),
        }

    @staticmethod
    async def list_questions(db: AsyncSession, tenant_id: str, status: str | None = None) -> list[ClaimQuestion]:
        query = select(ClaimQuestion).where(ClaimQuestion.tenant_id == tenant_id)
        if status:
            query = query.where(ClaimQuestion.status == status)
        result = await db.execute(query.order_by(ClaimQuestion.created_at.desc()))
        return list(result.scalars().all())

    @staticmethod
    async def list_rules(db: AsyncSession, tenant_id: str) -> list[TenantRule]:
        result = await db.execute(
            select(TenantRule).where(TenantRule.tenant_id == tenant_id).order_by(TenantRule.created_at.desc())
        )
        return list(result.scalars().all())

    @staticmethod
    async def list_jobs(db: AsyncSession, tenant_id: str) -> list[ProcessJob]:
        result = await db.execute(
            select(ProcessJob)
            .where(
                ProcessJob.tenant_id == tenant_id,
                ProcessJob.phase.is_not(None),
                ProcessJob.status.in_(tuple(OPEN_JOB_STATUSES)),
            )
            .order_by(ProcessJob.created_at.desc())
        )
        return list(result.scalars().all())

    @staticmethod
    async def get_job(db: AsyncSession, tenant_id: str, job_id: str) -> ProcessJob | None:
        result = await db.execute(
            select(ProcessJob).where(ProcessJob.tenant_id == tenant_id, ProcessJob.id == job_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def profile(db: AsyncSession, tenant: Tenant) -> dict:
        from app.domain.tenant_capabilities import capabilities_for, workflow_profile

        settings = tenant.settings_json or {}
        return {
            "tenant_id": tenant.id,
            "tenant_slug": tenant.slug,
            "workflow_profile": workflow_profile(settings),
            "single_operator": bool(settings.get("single_operator")),
            "capabilities": capabilities_for(settings),
        }


async def _claim(db: AsyncSession, tenant_id: str, claim_id: str) -> Claim:
    claim = await db.get(Claim, claim_id)
    if claim is None or claim.tenant_id != tenant_id:
        raise RegiaError("Pratica non trovata")
    return claim


async def _state(db: AsyncSession, tenant_id: str, code: str) -> TenantClaimState:
    state = (
        await db.execute(
            select(TenantClaimState).where(
                TenantClaimState.tenant_id == tenant_id,
                TenantClaimState.code == code,
                TenantClaimState.active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if state is None:
        raise RegiaError("Stato non previsto per questo studio")
    return state


async def _workflow(db: AsyncSession, claim: Claim) -> ClaimWorkflow:
    workflow = await db.get(ClaimWorkflow, claim.id)
    if workflow is None:
        workflow = ClaimWorkflow(claim_id=claim.id, tenant_id=claim.tenant_id)
        db.add(workflow)
        await db.flush()
    return workflow


async def _revision(db: AsyncSession, tenant_id: str, revision_id: str) -> ClaimEstimateRevision:
    revision = await db.get(ClaimEstimateRevision, revision_id)
    if revision is None or revision.tenant_id != tenant_id:
        raise RegiaError("Revisione non trovata")
    return revision


async def _open_job(db: AsyncSession, tenant_id: str, claim_id: str, job_id: str | None) -> ProcessJob | None:
    if job_id:
        job = await db.get(ProcessJob, job_id)
        if job and job.tenant_id == tenant_id and job.claim_id == claim_id and job.status in OPEN_JOB_STATUSES:
            return job
        return None
    return (
        await db.execute(
            select(ProcessJob).where(
                ProcessJob.tenant_id == tenant_id,
                ProcessJob.claim_id == claim_id,
                ProcessJob.phase.is_not(None),
                ProcessJob.status.in_(tuple(OPEN_JOB_STATUSES)),
            )
        )
    ).scalar_one_or_none()


LEASE_SCAN_LIMIT = 200


async def _serialize_leases(db: AsyncSession, tenant_id: str) -> None:
    """Lock advisory a livello di transazione, solo su PostgreSQL (altrove non serve)."""
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"regia_lease:{tenant_id}"})


def _write_state(claim: Claim, workflow: ClaimWorkflow, code: str) -> None:
    """Scrive insieme lo stato PerX e il codice del tenant, senza toccare la scelta manuale."""
    workflow.tenant_state_code = code
    if code in CHIARI_TO_PERX:
        claim.stato_corrente, claim.stato_substati = perx_state(code)
    else:
        claim.stato_corrente = code


async def _owned_job(db: AsyncSession, tenant_id: str, job_id: str, worker_id: str) -> ProcessJob:
    result = await db.execute(
        select(ProcessJob).where(ProcessJob.id == job_id, ProcessJob.tenant_id == tenant_id).with_for_update()
    )
    job = result.scalar_one_or_none()
    if (job is None or job.status != "processing" or job.lease_owner != worker_id
            or job.lease_expires_at is None or job.lease_expires_at <= _now()):
        raise RegiaError("Lavoro non in carico a questo worker")
    return job


async def _apply_review_state(db: AsyncSession, job: ProcessJob) -> None:
    # Solo le fasi con un esito del tenant toccano lo stato: la posta e i file no.
    if not job.claim_id or job.phase not in ESITI_FASE:
        return
    claim = await db.get(Claim, job.claim_id)
    if claim is None:
        return
    workflow = await db.get(ClaimWorkflow, claim.id)
    if (
        workflow
        and workflow.manual_state_at
        and job.started_at
        and workflow.manual_state_at >= job.started_at
    ):
        return
    # L'esito Chiari del lavoro (DAL_PERITO, STIMA_DA_RIVEDERE, CHIUSURA_DA_RIVEDERE) si conserva:
    # per PerX sono tutti «da revisionare», per il cruscotto del tenant no.
    _write_state(claim, workflow or await _workflow(db, claim), job.outcome or esito_fase(job.phase))


async def _max_proposed_amount(db: AsyncSession, claim_id: str) -> Decimal | None:
    result = await db.execute(
        select(func.max(ClaimAtto.amount)).where(ClaimAtto.claim_id == claim_id, ClaimAtto.kind == "inviato")
    )
    value = result.scalar_one_or_none()
    if value is None:
        return None
    return Decimal(str(value))


async def _assert_group_approved(db: AsyncSession, tenant_id: str, claim_id: str) -> None:
    memberships = (
        await db.execute(
            select(ClaimGroupMember.group_id)
            .join(ClaimGroup, ClaimGroup.id == ClaimGroupMember.group_id)
            .where(
                ClaimGroupMember.claim_id == claim_id,
                ClaimGroupMember.tenant_id == tenant_id,
                ClaimGroup.kind == "collegati",
            )
        )
    ).scalars().all()
    if not memberships:
        return
    member_ids = (
        await db.execute(select(ClaimGroupMember.claim_id).where(ClaimGroupMember.group_id.in_(memberships)))
    ).scalars().all()
    for member_id in member_ids:
        latest = (
            await db.execute(
                select(ClaimEstimateRevision)
                .where(ClaimEstimateRevision.claim_id == member_id)
                .order_by(ClaimEstimateRevision.revision_number.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest is None or latest.approved_at is None:
            raise RegiaError("I sinistri collegati si eseguono solo quando tutte le stime sono approvate")
