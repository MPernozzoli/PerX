"""Sala regia: profilo, stati, revisioni, questioni, regole, job."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.agent_access import RegiaActor, get_regia_actor, require_perito
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.regia import (
    CompitoResponse,
    EsitoRequest,
    HeartbeatRequest,
    JobCreateRequest,
    JobResponse,
    LeaseRequest,
    LeaseResponse,
    QuestionAnswerRequest,
    QuestionCreateRequest,
    QuestionResponse,
    RegiaProfileResponse,
    RevisionCreateRequest,
    RevisionResponse,
    RuleResponse,
    SignedIbanRequest,
    StateChangeRequest,
    TenantStateResponse,
)
from app.services.regia_service import RegiaError, RegiaService

router = APIRouter()


async def _tenant(db: AsyncSession, user: User) -> Tenant:
    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Studio non trovato")
    return tenant


def _as_http(exc: RegiaError) -> HTTPException:
    detail = str(exc)
    code = status.HTTP_404_NOT_FOUND if "non trovat" in detail else status.HTTP_409_CONFLICT
    return HTTPException(status_code=code, detail=detail)


@router.get("/profilo", response_model=RegiaProfileResponse)
async def regia_profile(
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    tenant = await _tenant(db, current_user)
    return await RegiaService.profile(db, tenant)


@router.get("/stati", response_model=list[TenantStateResponse])
async def list_states(
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    rows = await RegiaService.list_states(db, current_user.tenant_id)
    return [
        TenantStateResponse(
            code=row.code,
            label=row.label,
            description=row.description,
            actor=row.actor,
            is_meta=row.is_meta,
            sort_order=row.sort_order,
        )
        for row in rows
    ]


@router.post("/pratiche/{claim_id}/stato")
async def change_state(
    claim_id: str,
    payload: StateChangeRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    # Il worker può cambiare stato solo dentro un lavoro aperto (regola in `set_state`);
    # lo stato scelto dal perito è l'unico che conta come scelta manuale.
    source = "agente" if actor.is_agent else "perito"
    try:
        claim = await RegiaService.set_state(
            db,
            tenant_id=current_user.tenant_id,
            claim_id=claim_id,
            code=payload.code,
            source=source,
            job_id=payload.job_id,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return {"claim_id": claim.id, "stato": claim.stato_corrente}


@router.post("/pratiche/{claim_id}/revisioni", response_model=RevisionResponse, status_code=status.HTTP_201_CREATED)
async def save_revision(
    claim_id: str,
    payload: RevisionCreateRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    if actor.is_agent and payload.amount_exception_reason:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo il perito può autorizzare un importo inferiore a quello già proposto",
        )
    try:
        revision = await RegiaService.save_revision(
            db,
            tenant_id=current_user.tenant_id,
            claim_id=claim_id,
            revision_number=payload.revision_number,
            input_json=payload.input_json,
            calculation_json=payload.calculation_json,
            amount_exception_reason=payload.amount_exception_reason,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return revision


@router.post("/revisioni/{revision_id}/approva", response_model=RevisionResponse)
async def approve_revision(
    revision_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perito),
):
    try:
        revision = await RegiaService.approve_revision(
            db,
            tenant_id=current_user.tenant_id,
            revision_id=revision_id,
            user=current_user,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return revision


@router.get("/questioni", response_model=list[QuestionResponse])
async def list_questions(
    stato: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    return await RegiaService.list_questions(db, current_user.tenant_id, stato)


@router.post("/questioni", response_model=QuestionResponse, status_code=status.HTTP_201_CREATED)
async def open_question(
    payload: QuestionCreateRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    try:
        question = await RegiaService.open_question(
            db,
            tenant_id=current_user.tenant_id,
            claim_id=payload.claim_id,
            job_id=payload.job_id,
            question_type=payload.question_type,
            description=payload.description,
            raised_level=payload.raised_level,
            evidence=payload.evidence,
            options=payload.options,
            recommendation=payload.recommendation,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return question


@router.post("/questioni/{question_id}/risposta", response_model=QuestionResponse)
async def answer_question(
    question_id: str,
    payload: QuestionAnswerRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perito),
):
    try:
        question, _rule = await RegiaService.answer_question(
            db,
            tenant_id=current_user.tenant_id,
            question_id=question_id,
            user=current_user,
            answer_text=payload.answer_text,
            scope=payload.scope,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return question


@router.get("/regole", response_model=list[RuleResponse])
async def list_rules(
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    return await RegiaService.list_rules(db, current_user.tenant_id)


@router.post("/regole/{rule_id}/conferma", response_model=RuleResponse)
async def confirm_rule(
    rule_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perito),
):
    try:
        rule = await RegiaService.confirm_rule(db, tenant_id=current_user.tenant_id, rule_id=rule_id)
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return rule


@router.get("/lavori", response_model=list[JobResponse])
async def list_jobs(
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    return await RegiaService.list_jobs(db, current_user.tenant_id)


@router.post("/lavori", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def enqueue_job(
    payload: JobCreateRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    try:
        job = await RegiaService.enqueue_job(
            db,
            tenant_id=current_user.tenant_id,
            claim_id=payload.claim_id,
            job_type=payload.job_type,
            phase=payload.phase,
            resource=payload.resource,
            created_by_user_id=current_user.id,
            input_json=payload.input_json,
            model_level=payload.model_level,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return job


@router.post("/lavori/prendi", response_model=LeaseResponse)
async def take_job(
    payload: LeaseRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    job = await RegiaService.lease_next(
        db,
        tenant_id=current_user.tenant_id,
        worker_id=payload.worker_id,
        mac_idle=payload.mac_idle,
        supported_job_types=payload.supported_job_types,
        supported_model_levels=payload.supported_model_levels,
        supported_resources=payload.supported_resources,
    )
    await db.commit()
    return LeaseResponse(job=JobResponse.model_validate(job) if job else None)


@router.post("/lavori/{job_id}/heartbeat", response_model=JobResponse)
async def heartbeat_job(
    job_id: str,
    payload: HeartbeatRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    try:
        job = await RegiaService.heartbeat(
            db,
            tenant_id=current_user.tenant_id,
            job_id=job_id,
            worker_id=payload.worker_id,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return job


@router.get("/lavori/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    job = await RegiaService.get_job(db, current_user.tenant_id, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lavoro non trovato")
    return job


@router.post("/lavori/{job_id}/esito", response_model=JobResponse)
async def report_job(
    job_id: str,
    payload: EsitoRequest,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    try:
        job = await RegiaService.report_esito(
            db,
            tenant_id=current_user.tenant_id,
            job_id=job_id,
            worker_id=payload.worker_id,
            ok=payload.ok,
            output=payload.output,
            model_level=payload.model_level,
            duration_ms=payload.duration_ms,
            cost_amount=payload.cost_amount,
            error=payload.error,
            rinviato=payload.rinviato,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return job


@router.get("/compiti/{compito}", response_model=CompitoResponse)
async def task_level(
    compito: str,
    db: AsyncSession = Depends(get_db),
    actor: RegiaActor = Depends(get_regia_actor),
):
    current_user = actor.user
    try:
        described = await RegiaService.istruzioni_compito(db, current_user.tenant_id, compito)
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return described


@router.post("/pratiche/{claim_id}/atto-firmato/iban")
async def register_signed_iban(
    claim_id: str,
    payload: SignedIbanRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perito),
):
    try:
        atto, question = await RegiaService.register_signed_iban(
            db,
            tenant_id=current_user.tenant_id,
            claim_id=claim_id,
            iban=payload.iban,
            beneficiary=payload.beneficiary,
            amount=payload.amount,
        )
        await db.commit()
    except RegiaError as exc:
        raise _as_http(exc) from exc
    return {
        "registrato": atto is not None,
        "atto_id": atto.id if atto else None,
        "questione_id": question.id if question else None,
        "questione_tipo": question.question_type if question else None,
    }
