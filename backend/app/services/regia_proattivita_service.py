"""Lavoro proattivo della Regia sul Mac: che cosa fare, che cosa dare al worker, che cosa accettare.

Il worker (Apple Intelligence sul dispositivo) legge e propone. Questo modulo:
- pianifica i lavori di una pratica (posta, file, bozza di perizia) rispettando «un solo lavoro
  aperto per pratica» e senza ripianificare ciò che è già stato tentato;
- consegna al worker solo i materiali della pratica del suo lavoro;
- riapplica le regole L0 all'uscita del worker e scrive solo ciò che le supera.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.claim_mail_match import plain_mail_text
from app.domain.regia_invariants import OPEN_JOB_STATUSES
from app.domain.regia_proattivita import (
    CATEGORIE_CLAUSOLA,
    CATEGORIE_VOCE,
    TAG_DOCUMENTO,
    chiusura_automatica_ammessa,
    importo_decimale,
    valida_classificazioni,
    valida_escalation,
    valuta_atto_firmato,
)
from app.domain.regia_passaggi import SCARICO, blocchi, imposta, normalizza, tracciati
from app.domain.regia_scala import ESITI_FASE, esito_fase
from app.models.claim import Claim
from app.models.document import Document
from app.models.attachment import Attachment
from app.models.email import Email, EmailClaimLink, Mailbox
from app.models.process_job import ProcessJob
from app.models.regia import ClaimAtto, ClaimEstimateRevision, ClaimQuestion, ClaimWorkflow

HORIZON = timedelta(days=30)
MAX_DOCS_PER_JOB = 12
MAX_FILE_BYTES = 25 * 1024 * 1024
TAG_PER_LA_BOZZA = frozenset({"polizza", "denuncia", "fattura", "preventivo", "incarico"})
_LEGGIBILI = ("application/pdf", "image/", "text/")
_ESTENSIONI = {"pdf", "png", "jpg", "jpeg", "heic", "heif", "tif", "tiff", "txt"}


class ControlloFallito(ValueError):
    """L'uscita del worker non supera i controlli L0: conta come tentativo fallito."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _chiave(prefisso: str, tenant_id: str, *parti: str) -> str:
    return f"{prefisso}:{tenant_id}:{':'.join(parti)}"


def _impronta(ids: list[str]) -> str:
    return hashlib.sha1("|".join(sorted(ids)).encode()).hexdigest()[:16]


def _leggibile(doc: Document) -> bool:
    mime = (doc.mime_type or "").lower()
    if mime.startswith(_LEGGIBILI):
        return True
    return (doc.extension or doc.file_name.rsplit(".", 1)[-1]).lower().lstrip(".") in _ESTENSIONI


def _regia_meta(doc: Document) -> dict[str, Any]:
    meta = doc.metadata_json if isinstance(doc.metadata_json, dict) else {}
    regia = meta.get("regia")
    return regia if isinstance(regia, dict) else {}


class ProattivitaService:
    # ------------------------------------------------------------------ pianificazione

    @staticmethod
    async def plan_work(
        db: AsyncSession,
        *,
        tenant_id: str,
        claim_id: str | None = None,
        max_jobs: int = 10,
    ) -> list[ProcessJob]:
        """Accoda al più un lavoro per pratica, nell'ordine posta → file → bozza. Idempotente."""
        from app.services.regia_service import RegiaError, RegiaService

        since = _now() - HORIZON
        busy = set(
            (
                await db.execute(
                    select(ProcessJob.claim_id).where(
                        ProcessJob.tenant_id == tenant_id,
                        ProcessJob.claim_id.is_not(None),
                        ProcessJob.phase.is_not(None),
                        ProcessJob.status.in_(tuple(OPEN_JOB_STATUSES)),
                    )
                )
            ).scalars().all()
        )
        created: list[ProcessJob] = []

        async def enqueue(claim: str, *, anche_chiusa: bool = False, **kwargs: Any) -> None:
            if claim in busy or len(created) >= max_jobs:
                return
            # Una pratica chiusa o revocata non si rilavora (atto firmato tardivo: niente riepilogo né ReClaim).
            # Le mail restano da leggere: i chiarimenti del liquidatore arrivano spesso dopo la chiusura.
            if not anche_chiusa:
                record = await db.get(Claim, claim)
                if record is None or record.closed_at is not None or record.stato_corrente in ("chiusa", "revocata"):
                    return
            try:
                job = await RegiaService.enqueue_job(
                    db, tenant_id=tenant_id, claim_id=claim, created_by_user_id=None, **kwargs
                )
            except RegiaError:
                return
            busy.add(claim)
            created.append(job)

        def known(keys: list[str]):
            return select(ProcessJob.idempotency_key).where(ProcessJob.idempotency_key.in_(keys))

        # 0) atto firmato riconosciuto dalla classificazione della mail: verifica dell'allegato
        classified = (
            await db.execute(
                select(ProcessJob).where(
                    ProcessJob.tenant_id == tenant_id,
                    ProcessJob.job_type == "classifica_mail",
                    ProcessJob.status == "completed",
                    ProcessJob.claim_id.is_not(None),
                    ProcessJob.completed_at >= since,
                    *([ProcessJob.claim_id == claim_id] if claim_id else []),
                ).order_by(ProcessJob.completed_at.asc()).limit(200)
            )
        ).scalars().all()
        candidates = [
            job for job in classified if isinstance(job.result_json, dict) and job.result_json.get("classe") == "atto_firmato"
        ]
        keys = {
            job.id: _chiave("verifica_atto_firmato", tenant_id, str((job.input_json or {}).get("email_id")), job.claim_id)
            for job in candidates
            if (job.input_json or {}).get("email_id")
        }
        seen = set((await db.execute(known(list(keys.values())))).scalars().all()) if keys else set()
        for job in candidates:
            key = keys.get(job.id)
            if key and key not in seen:
                await enqueue(
                    job.claim_id,
                    job_type="verifica_atto_firmato",
                    phase="chiusura",
                    resource="modello_locale",
                    input_json={"email_id": job.input_json["email_id"]},
                    idempotency_key=key,
                )

        # 1) mail collegate a una pratica aperta, non ancora classificate
        own = {
            (address or "").lower()
            for address in (await db.execute(select(Mailbox.email_address).where(Mailbox.tenant_id == tenant_id))).scalars().all()
        }
        rows = (
            await db.execute(
                select(EmailClaimLink.claim_id, Email)
                .join(Email, Email.id == EmailClaimLink.email_id)
                .join(Claim, Claim.id == EmailClaimLink.claim_id)
                .where(
                    EmailClaimLink.tenant_id == tenant_id,
                    Email.received_at >= since,
                    *([EmailClaimLink.claim_id == claim_id] if claim_id else []),
                )
                .order_by(Email.received_at.asc())
                .limit(300)
            )
        ).all()
        mail_keys = {(claim, email.id): _chiave("classifica_mail", tenant_id, email.id, claim) for claim, email in rows}
        done = set((await db.execute(known(list(mail_keys.values())))).scalars().all()) if mail_keys else set()
        for claim, email in rows:
            key = mail_keys[(claim, email.id)]
            if key in done or (email.from_address or "").lower() in own:
                continue
            names = (
                await db.execute(select(Attachment.file_name).where(Attachment.email_id == email.id).limit(10))
            ).scalars().all()
            await enqueue(
                claim,
                anche_chiusa=True,
                job_type="classifica_mail",
                phase="posta",
                resource="modello_locale",
                input_json={
                    "email_id": email.id,
                    "subject": (email.subject or "")[:500],
                    "body": plain_mail_text(email.body_text, email.body_html).strip()[:8000],
                    "allegati": list(names),
                },
                idempotency_key=key,
            )

        # 2) file recenti non ancora classificati
        docs = (
            await db.execute(
                select(Document)
                .join(Claim, Claim.id == Document.claim_id)
                .where(
                    Document.tenant_id == tenant_id,
                    Document.claim_id.is_not(None),
                    Document.status == "active",
                    Document.uploaded_at >= since,
                    Claim.closed_at.is_(None),
                    *([Document.claim_id == claim_id] if claim_id else []),
                )
                .order_by(Document.uploaded_at.asc())
                .limit(500)
            )
        ).scalars().all()
        by_claim: dict[str, list[Document]] = {}
        for doc in docs:
            by_claim.setdefault(doc.claim_id, []).append(doc)
        workflows = {
            row.claim_id: row.passages_json
            for row in (
                await db.execute(select(ClaimWorkflow).where(ClaimWorkflow.claim_id.in_(list(by_claim) or [""])))
            ).scalars().all()
        }
        # Una pratica seguita dai passaggi passa alla lettura quando lo scarico ha prodotto qualcosa
        # (pronto, o parziale: si legge ciò che c'è). Mentre scarica ancora, non si rincorrono i file.
        pending_docs = {
            claim: [d for d in items if _leggibile(d) and not _regia_meta(d)][:MAX_DOCS_PER_JOB]
            for claim, items in by_claim.items()
            if not tracciati(workflows.get(claim))
            or normalizza(workflows.get(claim))["download"]["stato"] in ("pronto", "parziale")
        }
        doc_keys = {
            claim: _chiave("classifica_documento", tenant_id, claim, _impronta([d.id for d in items]))
            for claim, items in pending_docs.items()
            if items
        }
        done_docs = set((await db.execute(known(list(doc_keys.values())))).scalars().all()) if doc_keys else set()
        for claim, items in pending_docs.items():
            key = doc_keys.get(claim)
            if key and key not in done_docs:
                await enqueue(
                    claim,
                    job_type="classifica_documento",
                    phase="documenti",
                    resource="modello_locale",
                    # Il vocabolario viaggia con il lavoro: il worker non ne tiene una copia.
                    input_json={"document_ids": [d.id for d in items], "tag_ammessi": sorted(TAG_DOCUMENTO)},
                    idempotency_key=key,
                )

        # 3) bozza di perizia: serve la polizza classificata e almeno un documento di danno
        with_revision = set(
            (
                await db.execute(
                    select(ClaimEstimateRevision.claim_id).where(ClaimEstimateRevision.tenant_id == tenant_id)
                )
            ).scalars().all()
        )
        attesa_sopralluogo = set(
            (
                await db.execute(
                    select(ClaimWorkflow.claim_id).where(
                        ClaimWorkflow.claim_id.in_(list(by_claim) or [""]),
                        ClaimWorkflow.tenant_state_code == "ATTESA_SOPRALLUOGO",
                    )
                )
            ).scalars().all()
        )
        for claim, items in by_claim.items():
            if claim in with_revision or claim in busy:
                continue
            # In attesa del sopralluogo la perizia non la fanno gli agenti (stato ATTESA_SOPRALLUOGO).
            if claim in attesa_sopralluogo:
                continue
            # Lo scarico del sinistro (scheda SF, documenti, foto) deve essere completo prima di stimare.
            if blocchi("stima", workflows.get(claim), ha_stima=False):
                continue
            tagged = [d for d in items if _regia_meta(d).get("applicato") and _regia_meta(d).get("tag") in TAG_PER_LA_BOZZA]
            tags = {_regia_meta(d).get("tag") for d in tagged}
            if "polizza" not in tags or not tags & {"denuncia", "fattura", "preventivo"}:
                continue
            key = _chiave("bozza_perizia", tenant_id, claim, _impronta([d.id for d in tagged]))
            if (await db.execute(known([key]))).first() is not None:
                continue
            await enqueue(
                claim,
                job_type="bozza_perizia",
                phase="nuovo_incarico",
                resource="modello_locale",
                input_json={
                    "document_ids": [d.id for d in tagged],
                    "categorie_voce": sorted(CATEGORIE_VOCE),
                    "categorie_clausola": sorted(CATEGORIE_CLAUSOLA),
                },
                idempotency_key=key,
            )
        return created

    @staticmethod
    async def plan_on_event(db: AsyncSession, *, tenant_id: str, claim_id: str | None = None) -> int:
        """Gancio per gli eventi (mail nuove, sinistri, file arrivati): accoda subito i lavori, senza attendere il polling.

        Solo per gli studi col profilo Chiari. Non solleva mai: un errore qui non deve rompere la sincronizzazione.
        """
        from app.domain.tenant_capabilities import WORKFLOW_CHIARI, workflow_profile
        from app.models.tenant import Tenant

        try:
            tenant = await db.get(Tenant, tenant_id)
            if tenant is None or workflow_profile(tenant.settings_json) != WORKFLOW_CHIARI:
                return 0
            return len(await ProattivitaService.plan_work(db, tenant_id=tenant_id, claim_id=claim_id))
        except Exception:  # noqa: BLE001
            return 0

    # ------------------------------------------------------------------ materiali per il worker

    @staticmethod
    async def job_materials(db: AsyncSession, *, tenant_id: str, job_id: str, worker_id: str) -> dict[str, Any]:
        from app.services.regia_service import RegiaError, _claim, _owned_job

        job = await _owned_job(db, tenant_id, job_id, worker_id)
        if not job.claim_id:
            raise RegiaError("Il lavoro non ha una pratica")
        claim = await _claim(db, tenant_id, job.claim_id)
        items, email = await _items(db, job, claim)
        return {
            "job_id": job.id,
            "job_type": job.job_type,
            "claim": {
                "id": claim.id,
                "riferimento": claim.external_ref,
                "compagnia": claim.compagnia,
                "numero_sinistro": claim.numero_sinistro,
                "numero_polizza": claim.numero_polizza,
                "garanzia": claim.garanzia,
                "nome_assicurato": claim.nome_assicurato,
                "nome_contraente": claim.nome_contraente,
                "data_sinistro": claim.data_sinistro.isoformat() if claim.data_sinistro else None,
                "richiesta": str(claim.richiesta) if claim.richiesta is not None else None,
            },
            "email": email,
            "items": [item["meta"] for item in items],
        }

    @staticmethod
    async def material_bytes(
        db: AsyncSession, *, tenant_id: str, job_id: str, worker_id: str, kind: str, item_id: str
    ) -> tuple[bytes, str, str]:
        from app.services.regia_service import RegiaError, _claim, _owned_job
        from app.services.supabase_storage_service import SupabaseStorageService
        from app.services.vault_storage_service import VaultStorageService

        job = await _owned_job(db, tenant_id, job_id, worker_id)
        if not job.claim_id:
            raise RegiaError("Il lavoro non ha una pratica")
        claim = await _claim(db, tenant_id, job.claim_id)
        items, _email = await _items(db, job, claim)
        chosen = next((item for item in items if item["meta"]["kind"] == kind and item["meta"]["id"] == item_id), None)
        if chosen is None:
            raise RegiaError("Materiale non trovato per questo lavoro")
        record = chosen["record"]
        if (record.size_bytes or 0) > MAX_FILE_BYTES:
            raise RegiaError("File troppo grande per la lettura locale")
        try:
            if kind == "documento":
                content = await VaultStorageService.download_bytes(record.storage_path)
            else:
                content = await SupabaseStorageService.download(record.storage_path)
        except FileNotFoundError as exc:
            raise RegiaError("Materiale non trovato nell'archivio") from exc
        return content, record.file_name, record.mime_type or "application/octet-stream"

    # ------------------------------------------------------------------ esiti

    @staticmethod
    async def apply_outcome(db: AsyncSession, job: ProcessJob, payload: dict[str, Any]) -> dict[str, Any]:
        """Riapplica i controlli L0 e scrive gli effetti. Solleva ControlloFallito se non regge."""
        if job.job_type == "classifica_mail":
            return await _apply_mail(db, job, payload)
        if job.job_type == "classifica_documento":
            return await _apply_classification(db, job, payload)
        if job.job_type == "verifica_atto_firmato":
            return await _apply_signed_act(db, job, payload)
        if job.job_type == "bozza_perizia":
            return await _apply_draft(db, job, payload)
        return payload

    # ------------------------------------------------------------------ chiusura pronta

    @staticmethod
    async def closure_status(db: AsyncSession, *, tenant_id: str, claim_id: str) -> dict[str, Any]:
        from app.services.regia_service import _claim

        claim = await _claim(db, tenant_id, claim_id)
        job = (
            await db.execute(
                select(ProcessJob)
                .where(
                    ProcessJob.tenant_id == tenant_id,
                    ProcessJob.claim_id == claim.id,
                    ProcessJob.job_type == "verifica_atto_firmato",
                    ProcessJob.status == "completed",
                )
                .order_by(ProcessJob.completed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        atto = (
            await db.execute(
                select(ClaimAtto)
                .where(ClaimAtto.claim_id == claim.id, ClaimAtto.kind == "firmato", ClaimAtto.iban_verified.is_(True))
                .order_by(ClaimAtto.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        decision = ((job.result_json or {}).get("decisione") if job else None) or None
        return {
            "claim_id": claim.id,
            "stato": claim.stato_corrente,
            "lavoro_id": job.id if job else None,
            "decisione": decision,
            "pronta": bool(decision and decision.get("pronto")),
            "registrata": atto is not None,
            "atto_id": atto.id if atto else None,
        }

    @staticmethod
    async def confirm_closure(db: AsyncSession, *, tenant_id: str, claim_id: str):
        """Il perito conferma la proposta dell'agente: l'IBAN letto entra come IBAN dell'atto firmato."""
        from app.services.regia_service import RegiaError, RegiaService

        status = await ProattivitaService.closure_status(db, tenant_id=tenant_id, claim_id=claim_id)
        decision = status["decisione"]
        if not decision or not decision.get("pronto"):
            raise RegiaError("Nessuna proposta di chiusura pronta da confermare")
        if status["registrata"]:
            raise RegiaError("L'IBAN dell'atto firmato è già registrato")
        return await RegiaService.register_signed_iban(
            db,
            tenant_id=tenant_id,
            claim_id=claim_id,
            iban=decision["iban"],
            beneficiary=decision.get("beneficiario"),
            amount=importo_decimale(decision.get("importo")),
        )


# ---------------------------------------------------------------------- materiali (interni)


async def _items(db: AsyncSession, job: ProcessJob, claim: Claim) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Gli elementi che il lavoro può leggere: nient'altro della pratica, né di altre pratiche."""
    items: list[dict[str, Any]] = []
    email_info: dict[str, Any] | None = None
    wanted = job.input_json if isinstance(job.input_json, dict) else {}
    if job.job_type in ("classifica_documento", "bozza_perizia"):
        ids = [i for i in wanted.get("document_ids") or [] if isinstance(i, str)]
        if ids:
            docs = (
                await db.execute(
                    select(Document).where(
                        Document.id.in_(ids), Document.tenant_id == job.tenant_id, Document.claim_id == claim.id
                    )
                )
            ).scalars().all()
            for doc in docs:
                items.append({"record": doc, "meta": _doc_meta(doc)})
    elif job.job_type == "verifica_atto_firmato":
        email_id = wanted.get("email_id")
        linked = (
            await db.execute(
                select(EmailClaimLink.id).where(
                    EmailClaimLink.email_id == email_id,
                    EmailClaimLink.claim_id == claim.id,
                    EmailClaimLink.tenant_id == job.tenant_id,
                )
            )
        ).first()
        if linked is not None:
            email = await db.get(Email, email_id)
            if email is not None:
                email_info = {
                    "id": email.id,
                    "subject": (email.subject or "")[:500],
                    "from": email.from_address,
                    "received_at": email.received_at.isoformat() if email.received_at else None,
                    "body": plain_mail_text(email.body_text, email.body_html).strip()[:6000],
                }
                attachments = (
                    await db.execute(select(Attachment).where(Attachment.email_id == email.id, Attachment.tenant_id == job.tenant_id))
                ).scalars().all()
                for att in attachments:
                    items.append(
                        {
                            "record": att,
                            "meta": {
                                "kind": "allegato",
                                "id": att.id,
                                "file_name": att.file_name,
                                "mime_type": att.mime_type,
                                "size_bytes": int(att.size_bytes or 0),
                                "tag": None,
                            },
                        }
                    )
    return items, email_info


def _doc_meta(doc: Document) -> dict[str, Any]:
    regia = _regia_meta(doc)
    return {
        "kind": "documento",
        "id": doc.id,
        "file_name": doc.file_name,
        "mime_type": doc.mime_type,
        "size_bytes": int(doc.size_bytes or 0),
        "tag": regia.get("tag") if regia.get("applicato") else None,
    }


# ---------------------------------------------------------------------- effetti (interni)


def _aggiungi_tag(doc: Document, tag: str) -> None:
    current = doc.tags_json
    if isinstance(current, list):
        if tag not in current:
            doc.tags_json = [*current, tag]
    elif isinstance(current, dict):
        doc.tags_json = {**current, "regia_tag": tag}
    else:
        doc.tags_json = [tag]
    if not doc.category:
        doc.category = tag


async def _segna_lettura(db: AsyncSession, job: ProcessJob) -> None:
    """Letti tutti i documenti del lavoro: `lettura` è pronta se lo scarico è completo, altrimenti parziale."""
    workflow = await db.get(ClaimWorkflow, job.claim_id)
    if workflow is None or not tracciati(workflow.passages_json):
        return
    attuali = normalizza(workflow.passages_json)
    completo = all(attuali[pid]["stato"] == "pronto" for pid in SCARICO)
    nuovi, cambiato = imposta(
        workflow.passages_json, "lettura", "pronto" if completo else "parziale", chi="agente locale", quando=_now()
    )
    if cambiato:
        workflow.passages_json = nuovi


async def _apply_mail(db: AsyncSession, job: ProcessJob, payload: dict[str, Any]) -> dict[str, Any]:
    """La classe viene dal modello; se il modello ritiene che la mail richieda il perito, apre una Questione."""
    from app.services.regia_service import RegiaService

    risultato = {key: payload[key] for key in ("classe", "confidenza", "motivo") if key in payload}
    escalation = valida_escalation(payload.get("escalare"))
    if escalation:
        question = await RegiaService.open_question(
            db,
            tenant_id=job.tenant_id,
            claim_id=job.claim_id,
            job_id=job.id,
            question_type=f"mail_{escalation['tipo']}",
            description=escalation["motivo"],
            raised_level=job.model_level,
            evidence={"email_id": (job.input_json or {}).get("email_id"), "classe": payload.get("classe")},
            recommendation="L'agente ha ritenuto che questa mail richieda una decisione del perito.",
        )
        risultato["escalazione"] = {**escalation, "questione_id": question.id}
    return risultato


async def _apply_classification(db: AsyncSession, job: ProcessJob, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {i for i in (job.input_json or {}).get("document_ids") or [] if isinstance(i, str)}
    rows = [row for row in valida_classificazioni(payload) if row["document_id"] in allowed]
    if not rows:
        raise ControlloFallito("Nessuna classificazione valida per i file del lavoro")
    docs = {
        doc.id: doc
        for doc in (
            await db.execute(
                select(Document).where(
                    Document.id.in_([row["document_id"] for row in rows]),
                    Document.tenant_id == job.tenant_id,
                    Document.claim_id == job.claim_id,
                )
            )
        ).scalars().all()
    }
    stamped = _now().isoformat()
    applied = 0
    for row in rows:
        doc = docs.get(row["document_id"])
        if doc is None:
            continue
        meta = dict(doc.metadata_json) if isinstance(doc.metadata_json, dict) else {}
        meta["regia"] = {
            "tag": row["tag"],
            "confidenza": row["confidenza"],
            "fonte": row["fonte"],
            "pagina": row["pagina"],
            "motivo": row["motivo"],
            "applicato": row["applicato"],
            "livello": job.model_level,
            "job_id": job.id,
            "classificato_at": stamped,
        }
        doc.metadata_json = meta
        if row["applicato"]:
            _aggiungi_tag(doc, row["tag"])
            applied += 1
    if not (allowed - {row["document_id"] for row in rows}):
        await _segna_lettura(db, job)
    return {
        "classificazioni": rows,
        "applicati": applied,
        "da_verificare": sum(1 for row in rows if not row["applicato"]),
        "non_classificati": sorted(allowed - {row["document_id"] for row in rows}),
    }


async def _apply_signed_act(db: AsyncSession, job: ProcessJob, payload: dict[str, Any]) -> dict[str, Any]:
    from app.services.regia_service import RegiaService, _claim

    claim = await _claim(db, job.tenant_id, job.claim_id)
    previous = (
        await db.execute(
            select(ClaimAtto)
            .where(ClaimAtto.claim_id == claim.id, ClaimAtto.iban.is_not(None))
            .order_by(ClaimAtto.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    latest = (
        await db.execute(
            select(ClaimEstimateRevision)
            .where(ClaimEstimateRevision.claim_id == claim.id)
            .order_by(ClaimEstimateRevision.revision_number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    avvisi = [str(a).strip()[:240] for a in payload.get("avvisi") or [] if isinstance(a, str) and a.strip()][:10]
    decision = valuta_atto_firmato(
        payload,
        titolari=[claim.nome_contraente, claim.nome_assicurato],
        iban_precedente=previous.iban if previous else None,
        importo_atteso=Decimal(str(latest.liquidabile)) if latest and latest.liquidabile is not None else None,
    )
    if decision.questione:
        await RegiaService.open_question(
            db,
            tenant_id=job.tenant_id,
            claim_id=claim.id,
            job_id=job.id,
            question_type=decision.questione,
            description=" ".join([decision.motivo, *avvisi]).strip(),
            raised_level=job.model_level,
            evidence={
                "iban": decision.iban,
                "intestatario": decision.beneficiario,
                "controlli": decision.controlli,
                "avvisi": avvisi,
            },
            recommendation="Verifica l'allegato prima di preparare la chiusura.",
        )
    # Chiusura senza problemi (atto firmato, IBAN confermato dalle prove, stima approvata, nessuna Questione
    # aperta): l'IBAN si registra da solo e la pratica passa a «da chiudere». Il resto è una proposta del perito.
    firmato = decision.controlli.get("e_atto") and decision.controlli.get("firmato")
    automatica = {"eseguita": False, "motivo": ""}
    if not decision.questione:
        aperte = (
            await db.execute(
                select(func.count()).select_from(ClaimQuestion).where(
                    ClaimQuestion.claim_id == claim.id, ClaimQuestion.status == "aperta"
                )
            )
        ).scalar_one()
        ammessa, motivo = chiusura_automatica_ammessa(
            decision,
            stima_approvata=bool(latest and latest.approved_at is not None),
            questioni_aperte=aperte,
            avvisi=len(avvisi),
        )
        automatica["motivo"] = motivo
        if ammessa:
            atto, question = await RegiaService.register_signed_iban(
                db,
                tenant_id=job.tenant_id,
                claim_id=claim.id,
                iban=decision.iban or "",
                beneficiary=decision.beneficiario,
                amount=decision.importo,
            )
            if atto is not None:
                automatica["eseguita"] = True
                job.outcome = "ok"
                await _stato_da_chiudere(db, claim)
            else:
                automatica["motivo"] = "L'IBAN richiede il perito"
    if not automatica["eseguita"]:
        job.outcome = ESITI_FASE["chiusura"] if firmato else "ok"
    return {
        "chiusura_automatica": automatica,
        "documento_id": payload.get("documento_id"),
        "iban_documento_id": payload.get("iban_documento_id"),
        "pagina_firma": payload.get("pagina_firma"),
        "firma": payload.get("firma") if isinstance(payload.get("firma"), dict) else None,
        "avvisi": avvisi,
        "decisione": decision.as_dict(),
    }


async def _stato_da_chiudere(db: AsyncSession, claim: Claim) -> None:
    from app.services.regia_service import _workflow, _write_state

    _write_state(claim, await _workflow(db, claim), "DA_CHIUDERE")


async def _apply_draft(db: AsyncSession, job: ProcessJob, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("parziale") is True:
        # Nessuna revisione e nessun cambio di stato: la pratica resta al perito, con l'elenco di ciò che manca.
        keep = {key: payload[key] for key in ("partite", "garanzie", "beni", "fonti", "avvisi") if key in payload}
        mancanti = [str(m).strip()[:240] for m in payload.get("mancanti") or [] if isinstance(m, str) and m.strip()]
        return {**keep, "parziale": True, "mancanti": mancanti[:20]}
    number = payload.get("revision_number")
    revision = (
        await db.execute(
            select(ClaimEstimateRevision).where(
                ClaimEstimateRevision.claim_id == job.claim_id,
                ClaimEstimateRevision.tenant_id == job.tenant_id,
                ClaimEstimateRevision.revision_number == number,
            )
        )
    ).scalar_one_or_none()
    declared = importo_decimale(payload.get("liquidabile"))
    if revision is None:
        raise ControlloFallito("La revisione dichiarata dalla bozza non è stata salvata")
    if declared is None or revision.liquidabile is None or abs(Decimal(str(revision.liquidabile)) - declared) > Decimal("0.01"):
        raise ControlloFallito("Il liquidabile dichiarato non coincide con la revisione salvata")
    avvisi_bozza = [a for a in payload.get("avvisi") or [] if isinstance(a, str) and a.strip()]
    # Bozza completa, calcolata da StimaEngine e senza avvisi: la pratica arriva a «atto pronto».
    # Con un avviso o una criticità resta al perito (DAL_PERITO). L'approvazione della stima resta sua.
    job.outcome = esito_fase(job.phase) if avvisi_bozza else "ATTO_PRONTO"
    keep = {key: payload[key] for key in ("voci", "voci_escluse", "fonti", "avvisi", "partite", "garanzie", "beni") if key in payload}
    return {
        **keep,
        "revision_number": number,
        "revision_id": revision.id,
        "liquidabile": str(declared),
        "da_approvare": revision.approved_at is None,
    }
