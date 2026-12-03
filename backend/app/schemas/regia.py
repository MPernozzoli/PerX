"""Schemi della Regia."""
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class RegiaProfileResponse(BaseModel):
    tenant_id: str
    tenant_slug: str
    workflow_profile: str
    single_operator: bool
    capabilities: dict[str, bool]


class TenantStateResponse(BaseModel):
    code: str
    label: str
    description: str | None = None
    actor: str | None = None
    is_meta: bool
    sort_order: int


class StateChangeRequest(BaseModel):
    code: str
    source: str = "perito"
    job_id: str | None = None


class RevisionCreateRequest(BaseModel):
    revision_number: int = Field(ge=1)
    input_json: dict[str, Any]
    calculation_json: dict[str, Any]
    amount_exception_reason: str | None = None


class RevisionResponse(BaseModel):
    id: str
    claim_id: str
    revision_number: int
    economic_hash: str | None
    liquidabile: Decimal | None
    approved_at: datetime | None
    inherited_from_revision_id: str | None
    amount_exception_reason: str | None

    model_config = {"from_attributes": True}


class QuestionCreateRequest(BaseModel):
    claim_id: str | None = None
    job_id: str | None = None
    question_type: str
    description: str
    raised_level: str | None = None
    evidence: dict[str, Any] | list[Any] | None = None
    options: list[Any] | None = None
    recommendation: str | None = None


class QuestionAnswerRequest(BaseModel):
    answer_text: str = Field(min_length=1)
    scope: str


class QuestionResponse(BaseModel):
    id: str
    claim_id: str | None
    question_type: str
    raised_level: str | None
    description: str
    recommendation: str | None
    answer_text: str | None
    answer_scope: str | None
    outcome: str | None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RuleResponse(BaseModel):
    id: str
    body: str
    rule_type: str
    author: str | None
    origin_label: str | None
    status: str
    version: int

    model_config = {"from_attributes": True}


class JobCreateRequest(BaseModel):
    claim_id: str
    job_type: str
    phase: str
    resource: str
    model_level: str | None = None
    input_json: dict[str, Any] = Field(default_factory=dict)


class JobResponse(BaseModel):
    id: str
    claim_id: str | None
    job_type: str
    phase: str | None
    resource: str | None
    model_level: str | None
    status: str
    outcome: str | None
    retry_count: int = 0
    last_error: str | None = None
    input_json: dict[str, Any] = Field(default_factory=dict)
    result_json: dict[str, Any] | None = None

    model_config = {"from_attributes": True}


class LeaseRequest(BaseModel):
    worker_id: str
    mac_idle: bool = False
    supported_job_types: list[str] | None = None
    supported_model_levels: list[str] | None = None
    supported_resources: list[str] | None = None


class LeaseResponse(BaseModel):
    job: JobResponse | None = None


class HeartbeatRequest(BaseModel):
    worker_id: str


class EsitoRequest(BaseModel):
    worker_id: str
    ok: bool = False
    output: dict[str, Any] = Field(default_factory=dict)
    model_level: str | None = None
    duration_ms: int | None = None
    cost_amount: Decimal | None = None
    error: str | None = None
    rinviato: bool = False


class CompitoResponse(BaseModel):
    task: str
    level: str
    resource: str
    instructions: str


class SignedIbanRequest(BaseModel):
    iban: str
    beneficiary: str | None = None
    amount: Decimal | None = None


class PassaggioRequest(BaseModel):
    stato: str
    nota: str | None = Field(default=None, max_length=300)


class PortaleRequest(BaseModel):
    stato: str


class FatturazioneRequest(BaseModel):
    importo: float
    motivo: str


class RelazioneControlloRequest(BaseModel):
    testo: str
    negativa: bool = False
    collegati: bool = False
    beni_comuni: bool = False


class CodaComandoRequest(BaseModel):
    comando: str
    valore: str | None = None


class EsclusioneVoce(BaseModel):
    id: str
    descrizione: str | None = None
    categoria: str | None = None


class EsclusioniRequest(BaseModel):
    voci: list[EsclusioneVoce] = Field(max_length=200)
    clausole: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class RevisionSummary(BaseModel):
    id: str
    revision_number: int
    liquidabile: Decimal | None
    economic_hash: str | None
    approved_at: datetime | None
    superseded_at: datetime | None

    model_config = {"from_attributes": True}
