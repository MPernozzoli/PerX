"""
Compatibility routes for legacy Hub clients now backed by FastAPI.
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.claim import Claim
from app.models.claim_event import ClaimEvent
from app.models.document import Document
from app.models.document_version import DocumentVersion
from app.models.email import Email, EmailClaimLink
from app.models.user import User
from app.services.gmail_sync_service import GmailSyncService, attachment_notice_fields, link_email_to_claims
from app.services.resend_email_service import ResendEmailMessage, ResendEmailService
from app.services.email_routing_service import EmailRoutingService
from app.services.vault_storage_service import VaultStorageService

router = APIRouter()


def _resolve_resend_from_address(payload: EmailSendRequest, current_user: User) -> str:
    try:
        return ResendEmailService.resolve_from_address(account_id=payload.accountId, user=current_user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _resend_attachments(payload: EmailSendRequest) -> list[dict]:
    return ResendEmailService.normalize_attachments(payload.attachments)


async def _send_email_via_resend(payload: EmailSendRequest, current_user: User) -> tuple[bool, str | None, str | None]:
    result = await ResendEmailService.send(
        ResendEmailMessage(
            from_address=_resolve_resend_from_address(payload, current_user),
            to=payload.to,
            cc=payload.cc,
            bcc=payload.bcc,
            subject=payload.subject,
            body=payload.body,
            is_html=payload.isHtml,
            in_reply_to=payload.inReplyTo,
            references=payload.references,
            attachments=_resend_attachments(payload),
        )
    )
    return result.success, result.message_id, result.error


class HeartbeatRequest(BaseModel):
    user_id: str
    client_info: Optional[str] = None


class FileUploadRequest(BaseModel):
    filename: str
    folder: str = ""
    data: str
    mimeType: Optional[str] = None


class EmailSendRequest(BaseModel):
    accountId: str
    to: list[str]
    cc: list[str] | None = None
    bcc: list[str] | None = None
    subject: str
    body: str
    isHtml: bool = True
    replyToThreadId: Optional[str] = None
    inReplyTo: Optional[str] = None
    references: Optional[str] = None
    attachments: list[dict] | None = None


class EmailScheduleRequest(BaseModel):
    accountId: str
    to: list[str]
    cc: list[str] | None = None
    subject: str
    body: str
    scheduledFor: datetime
    sinistroRef: Optional[str] = None


class ChatAssociateRequest(BaseModel):
    sinistroRef: str


class VaultRestoreRequest(BaseModel):
    originalPath: Optional[str] = None


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def _find_claim(db: AsyncSession, current_user: User, claim_ref: str) -> Claim | None:
    result = await db.execute(
        select(Claim).where(
            Claim.tenant_id == current_user.tenant_id,
            (Claim.id == claim_ref) | (Claim.external_ref == claim_ref),
        ).order_by(Claim.updated_at.desc(), Claim.created_at.desc())
    )
    return result.scalars().first()


async def _resolve_claim_or_404(db: AsyncSession, current_user: User, claim_ref: str) -> Claim:
    claim = await _find_claim(db, current_user, claim_ref)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return claim


def _claim_ref(claim: Claim) -> str:
    return claim.external_ref or claim.id


def _document_to_vault_dto(document: Document, claim_ref: str) -> dict:
    metadata = document.metadata_json or {}
    return {
        "id": document.id,
        "sinistroRef": claim_ref,
        "filename": document.file_name,
        "folder": metadata.get("hub_folder") or "",
        "size": int(document.size_bytes or 0),
        "mimeType": document.mime_type,
        "checksum": document.checksum_sha256 or document.checksum_md5,
        "createdAt": document.uploaded_at,
        "modifiedAt": document.uploaded_at,
        "status": document.status,
        "logicalPath": document.logical_path,
        "storageProvider": document.storage_provider,
        "versionNo": document.version_no,
    }


def _folder_status_from_documents(claim_ref: str, documents: list[Document]) -> dict:
    total_size = sum(int(item.size_bytes or 0) for item in documents)
    last_sync_at = max((item.uploaded_at for item in documents if item.uploaded_at), default=None)
    return {
        "sinistroRef": claim_ref,
        "status": "available",
        "fileCount": len(documents),
        "totalSize": total_size,
        "lastSyncAt": last_sync_at,
    }


async def _vault_documents(db: AsyncSession, current_user: User, claim: Claim) -> list[Document]:
    result = await db.execute(
        select(Document).where(
            Document.tenant_id == current_user.tenant_id,
            Document.claim_id == claim.id,
            Document.source_type == "hub_vault",
            Document.status == "active",
        ).order_by(Document.uploaded_at.desc())
    )
    return list(result.scalars().all())


async def _trashed_vault_documents(db: AsyncSession, current_user: User, claim: Claim) -> list[Document]:
    result = await db.execute(
        select(Document).where(
            Document.tenant_id == current_user.tenant_id,
            Document.claim_id == claim.id,
            Document.source_type == "hub_vault",
            Document.status == "trashed",
        ).order_by(Document.uploaded_at.desc())
    )
    return list(result.scalars().all())


async def _resolve_document_or_404(db: AsyncSession, current_user: User, file_id: str) -> Document:
    result = await db.execute(
        select(Document).where(
            Document.id == file_id,
            Document.tenant_id == current_user.tenant_id,
        )
    )
    document = result.scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="File not found")
    return document


async def _next_document_version_no(db: AsyncSession, document_id: str) -> int:
    result = await db.execute(
        select(func.max(DocumentVersion.version_no)).where(DocumentVersion.document_id == document_id)
    )
    max_value = result.scalar_one_or_none()
    return int(max_value or 0) + 1


async def _snapshot_document_version(
    db: AsyncSession,
    *,
    current_user: User,
    claim_ref: str,
    document: Document,
    reason: str,
) -> DocumentVersion:
    version_no = await _next_document_version_no(db, document.id)
    version_path = VaultStorageService.build_version_relative_path(
        current_user.tenant_id,
        claim_ref,
        document.id,
        version_no,
        document.file_name,
    )
    await VaultStorageService.copy_file(document.storage_path, version_path, overwrite=True)
    version = DocumentVersion(
        id=str(uuid.uuid4()),
        tenant_id=current_user.tenant_id,
        document_id=document.id,
        version_no=version_no,
        storage_path=version_path,
        size_bytes=document.size_bytes,
        checksum_sha256=document.checksum_sha256,
        created_by_user_id=current_user.id,
        metadata_json={
            "reason": reason,
            "document_status": document.status,
            "logical_path": document.logical_path,
            "file_name": document.file_name,
        },
    )
    db.add(version)
    return version


async def _unique_active_file_name(
    db: AsyncSession,
    *,
    tenant_id: str,
    claim_id: str,
    folder: str,
    file_name: str,
) -> str:
    folder = folder.strip().strip("/")
    name = file_name
    counter = 1
    while True:
        logical_path = f"{folder}/{name}" if folder else name
        result = await db.execute(
            select(Document.id).where(
                Document.tenant_id == tenant_id,
                Document.claim_id == claim_id,
                Document.source_type == "hub_vault",
                Document.logical_path == logical_path,
                Document.status == "active",
            )
        )
        if result.scalar_one_or_none() is None:
            return name
        stem, ext = (name.rsplit(".", 1) + [""])[:2] if "." in name else [name, ""]
        name = f"{stem}_{counter}.{ext}" if ext else f"{stem}_{counter}"
        counter += 1


def _trash_item_dto(document: Document, claim_ref: str) -> dict:
    metadata = document.metadata_json or {}
    deleted_at = metadata.get("trashed_at")
    return {
        "id": document.id,
        "sinistroRef": claim_ref,
        "fileName": document.file_name,
        "originalPath": metadata.get("original_logical_path") or document.logical_path,
        "deletedAt": deleted_at,
        "size": int(document.size_bytes or 0),
        "mimeType": document.mime_type,
        "checksum": document.checksum_sha256 or document.checksum_md5,
    }


def _document_version_dto(version: DocumentVersion) -> dict:
    metadata = version.metadata_json or {}
    return {
        "id": version.id,
        "documentId": version.document_id,
        "versionNo": version.version_no,
        "size": int(version.size_bytes or 0),
        "checksum": version.checksum_sha256,
        "createdAt": version.created_at,
        "description": metadata.get("reason"),
        "metadata": metadata,
    }


def _email_metadata(email: Email) -> dict:
    if not email.raw_headers:
        return {}
    try:
        return json.loads(email.raw_headers)
    except json.JSONDecodeError:
        return {}


async def _linked_claim_refs(
    db: AsyncSession,
    tenant_id: str,
    email_ids: list[str],
) -> dict[str, str]:
    """Usa il legame relazionale quando `sinistroRef` manca dai metadati."""
    if not email_ids:
        return {}
    result = await db.execute(
        select(EmailClaimLink.email_id, Claim.external_ref)
        .join(Claim, Claim.id == EmailClaimLink.claim_id)
        .where(
            EmailClaimLink.tenant_id == tenant_id,
            Claim.tenant_id == tenant_id,
            EmailClaimLink.email_id.in_(email_ids),
        )
        .order_by(EmailClaimLink.created_at.asc())
    )
    refs: dict[str, str] = {}
    for email_id, external_ref in result.all():
        if external_ref and email_id not in refs:
            refs[email_id] = external_ref
    return refs


def _resolve_resend_schedule_from_address(account_id: str, current_user: User) -> str:
    try:
        return ResendEmailService.resolve_from_address(account_id=account_id, user=current_user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/health")
async def compat_health():
    return {
        "status": "healthy",
        "version": "fastapi-compat",
        "uptime": 0,
        "timestamp": datetime.now(timezone.utc),
    }


@router.post("/heartbeat")
async def heartbeat(
    payload: HeartbeatRequest,
    current_user: User = Depends(get_current_active_user),
):
    return {
        "status": "ok",
        "userId": payload.user_id,
        "tenantId": current_user.tenant_id,
        "timestamp": datetime.now(timezone.utc),
        "clientInfo": payload.client_info,
    }


@router.get("/vault/sinistri/{sinistro_ref}/files")
async def list_vault_files(
    sinistro_ref: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    claim = await _find_claim(db, current_user, sinistro_ref)
    if claim is None:
        return []
    claim_ref = _claim_ref(claim)
    documents = await _vault_documents(db, current_user, claim)
    return [_document_to_vault_dto(document, claim_ref) for document in documents]


@router.get("/vault/sinistri/{sinistro_ref}/status")
async def vault_status(
    sinistro_ref: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    claim = await _resolve_claim_or_404(db, current_user, sinistro_ref)
    documents = await _vault_documents(db, current_user, claim)
    return _folder_status_from_documents(_claim_ref(claim), documents)


@router.post("/vault/sinistri/{sinistro_ref}")
async def create_vault_folder(
    sinistro_ref: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    claim = await _resolve_claim_or_404(db, current_user, sinistro_ref)
    await VaultStorageService.ensure_claim_folder(current_user.tenant_id, _claim_ref(claim))
    documents = await _vault_documents(db, current_user, claim)
    return _folder_status_from_documents(_claim_ref(claim), documents)


@router.post("/vault/sinistri/{sinistro_ref}/upload")
async def upload_vault_file(
    sinistro_ref: str,
    payload: FileUploadRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    claim = await _resolve_claim_or_404(db, current_user, sinistro_ref)
    claim_ref = _claim_ref(claim)
    folder = payload.folder.strip().strip("/")
    content = base64.b64decode(payload.data.encode("utf-8"))
    await VaultStorageService.ensure_claim_folder(current_user.tenant_id, claim_ref)
    document_id = str(uuid.uuid4())
    requested_name = payload.filename or f"{document_id}.bin"
    file_name = await _unique_active_file_name(
        db,
        tenant_id=current_user.tenant_id,
        claim_id=claim.id,
        folder=folder,
        file_name=requested_name,
    )
    relative_path = VaultStorageService.build_relative_path(
        current_user.tenant_id,
        claim_ref,
        folder,
        file_name,
    )

    mime_type = payload.mimeType or mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    stored = await VaultStorageService.upload_bytes(
        tenant_id=current_user.tenant_id,
        claim_ref=claim_ref,
        relative_path=relative_path,
        content=content,
        mime_type=mime_type,
    )
    document = Document(
        id=document_id,
        tenant_id=current_user.tenant_id,
        claim_id=claim.id,
        folder_id=None,
        attachment_id=None,
        source_type="hub_vault",
        source_id=None,
        file_name=file_name,
        original_file_name=requested_name,
        mime_type=stored.mime_type,
        extension=Path(file_name).suffix.lstrip(".") or None,
        size_bytes=stored.size_bytes,
        storage_provider=VaultStorageService.provider_name(),
        storage_bucket=None,
        storage_path=stored.relative_path,
        logical_path=f"{folder}/{file_name}" if folder else file_name,
        checksum_sha256=stored.checksum_sha256,
        checksum_md5=None,
        version_no=1,
        status="active",
        category="vault",
        tags_json=["hub-compat", "vault", "nas" if settings.VAULT_STORAGE_PROVIDER == "mac_mini" else "local-storage"],
        uploaded_by_user_id=current_user.id,
        metadata_json={
            "hub_folder": folder,
            "sinistro_ref": claim_ref,
            "original_logical_path": f"{folder}/{requested_name}" if folder else requested_name,
        },
    )
    db.add(document)
    await db.commit()
    await db.refresh(document)
    return _document_to_vault_dto(document, claim_ref)


@router.get("/vault/files/{file_id}/download")
async def download_vault_file(
    file_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = await _resolve_document_or_404(db, current_user, file_id)
    if not document.storage_path:
        raise HTTPException(status_code=404, detail="File content not found")
    # Opt-in (default off): con provider S3 e flag attivo il client scarica direttamente da S3.
    if settings.VAULT_S3_PRESIGNED_DOWNLOADS and VaultStorageService.supports_presigned_downloads():
        presigned_url = await VaultStorageService.generate_download_url(
            document.storage_path,
            file_name=document.file_name,
            mime_type=document.mime_type,
        )
        if presigned_url:
            return RedirectResponse(url=presigned_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    try:
        content = await VaultStorageService.download_bytes(document.storage_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="File content not found") from exc

    headers = {
        "Content-Disposition": f'attachment; filename="{document.file_name}"',
        "Content-Length": str(len(content)),
    }
    return Response(content=content, media_type=document.mime_type or "application/octet-stream", headers=headers)


@router.delete("/vault/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vault_file(
    file_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = await _resolve_document_or_404(db, current_user, file_id)
    if document.status == "deleted":
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    claim_ref = (document.metadata_json or {}).get("sinistro_ref")
    if not claim_ref and document.claim_id:
        claim_result = await db.execute(select(Claim).where(Claim.id == document.claim_id))
        claim = claim_result.scalar_one_or_none()
        claim_ref = _claim_ref(claim) if claim else document.claim_id
    if not claim_ref:
        claim_ref = document.claim_id or "unknown"

    if document.status != "trashed":
        await _snapshot_document_version(
            db,
            current_user=current_user,
            claim_ref=str(claim_ref),
            document=document,
            reason="trash_before_delete",
        )
        trash_name = f"{int(datetime.now(timezone.utc).timestamp())}_{document.file_name}"
        trash_path = VaultStorageService.build_trash_relative_path(
            current_user.tenant_id,
            str(claim_ref),
            trash_name,
        )
        await VaultStorageService.move_file(document.storage_path, trash_path, overwrite=True)
        metadata = document.metadata_json or {}
        metadata["trashed_at"] = datetime.now(timezone.utc).isoformat()
        metadata["trash_path"] = trash_path
        metadata["original_logical_path"] = metadata.get("original_logical_path") or document.logical_path
        metadata["trash_file_name"] = trash_name
        document.storage_path = trash_path
        document.status = "trashed"
        document.metadata_json = metadata
    else:
        await VaultStorageService.delete_file(document.storage_path, missing_ok=True)
        document.status = "deleted"

    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/vault/files/{file_id}/export")
async def export_vault_file(
    file_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = await _resolve_document_or_404(db, current_user, file_id)
    metadata = document.metadata_json or {}
    claim_ref = metadata.get("sinistro_ref")
    if not claim_ref and document.claim_id:
        claim_result = await db.execute(select(Claim).where(Claim.id == document.claim_id))
        claim = claim_result.scalar_one_or_none()
        claim_ref = _claim_ref(claim) if claim else document.claim_id
    claim_ref = str(claim_ref or document.claim_id or "unknown")
    export_path = VaultStorageService.build_relative_path(
        current_user.tenant_id,
        claim_ref,
        "_export",
        document.file_name,
    )
    await VaultStorageService.move_file(document.storage_path, export_path, overwrite=True)

    metadata["hub_folder"] = "_export"
    document.storage_path = export_path
    document.logical_path = f"_export/{document.file_name}"
    document.metadata_json = metadata
    await db.commit()
    await db.refresh(document)

    return _document_to_vault_dto(document, str(claim_ref))


@router.get("/vault/sinistri/{sinistro_ref}/trash")
async def list_vault_trash(
    sinistro_ref: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    claim = await _resolve_claim_or_404(db, current_user, sinistro_ref)
    documents = await _trashed_vault_documents(db, current_user, claim)
    return [_trash_item_dto(document, _claim_ref(claim)) for document in documents]


@router.post("/vault/files/{file_id}/restore")
async def restore_vault_file(
    file_id: str,
    payload: VaultRestoreRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = await _resolve_document_or_404(db, current_user, file_id)
    if document.status != "trashed":
        raise HTTPException(status_code=409, detail="File is not in trash")

    metadata = document.metadata_json or {}
    claim_ref = metadata.get("sinistro_ref") or document.claim_id or "unknown"
    original_logical_path = payload.originalPath or metadata.get("original_logical_path") or document.logical_path or document.file_name
    folder, _, requested_name = original_logical_path.rpartition("/")
    file_name = await _unique_active_file_name(
        db,
        tenant_id=current_user.tenant_id,
        claim_id=document.claim_id,
        folder=folder,
        file_name=requested_name or document.file_name,
    )
    restored_path = VaultStorageService.build_relative_path(
        current_user.tenant_id,
        str(claim_ref),
        folder,
        file_name,
    )
    await VaultStorageService.move_file(document.storage_path, restored_path, overwrite=True)

    metadata.pop("trashed_at", None)
    metadata.pop("trash_path", None)
    metadata["hub_folder"] = folder
    metadata["original_logical_path"] = original_logical_path
    document.storage_path = restored_path
    document.logical_path = f"{folder}/{file_name}" if folder else file_name
    document.file_name = file_name
    document.status = "active"
    document.metadata_json = metadata
    await db.commit()
    await db.refresh(document)
    return _document_to_vault_dto(document, str(claim_ref))


@router.get("/vault/files/{file_id}/versions")
async def list_vault_file_versions(
    file_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = await _resolve_document_or_404(db, current_user, file_id)
    result = await db.execute(
        select(DocumentVersion).where(
            DocumentVersion.tenant_id == current_user.tenant_id,
            DocumentVersion.document_id == document.id,
        ).order_by(DocumentVersion.version_no.desc())
    )
    return [_document_version_dto(version) for version in result.scalars().all()]


@router.post("/vault/files/{file_id}/versions/{version_id}/restore")
async def restore_vault_file_version(
    file_id: str,
    version_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    document = await _resolve_document_or_404(db, current_user, file_id)
    if document.status != "active":
        raise HTTPException(status_code=409, detail="Only active files can restore versions")

    result = await db.execute(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == document.id,
            DocumentVersion.tenant_id == current_user.tenant_id,
        )
    )
    version = result.scalar_one_or_none()
    if not version:
        raise HTTPException(status_code=404, detail="Version not found")

    claim_ref = (document.metadata_json or {}).get("sinistro_ref") or document.claim_id or "unknown"
    await _snapshot_document_version(
        db,
        current_user=current_user,
        claim_ref=str(claim_ref),
        document=document,
        reason=f"restore_version_{version.version_no}",
    )
    await VaultStorageService.copy_file(version.storage_path, document.storage_path, overwrite=True)
    content = await VaultStorageService.download_bytes(document.storage_path)
    document.checksum_sha256 = _sha256(content)
    document.size_bytes = len(content)
    document.version_no = version.version_no
    metadata = document.metadata_json or {}
    metadata["restored_from_version_id"] = version.id
    metadata["restored_from_version_no"] = version.version_no
    document.metadata_json = metadata
    await db.commit()
    await db.refresh(document)
    return _document_to_vault_dto(document, str(claim_ref))


@router.get("/jobs/pending")
async def pending_jobs(limit: int = Query(10, ge=1, le=100)):
    return []


@router.post("/jobs/import/folder")
async def import_folder_job():
    now = datetime.now(timezone.utc)
    return {
        "id": str(uuid.uuid4()),
        "type": "import_folder",
        "status": "queued",
        "priority": 0,
        "createdAt": now,
        "startedAt": None,
        "completedAt": None,
        "errorMessage": None,
    }


@router.get("/emails")
async def compat_list_emails(
    user: Optional[str] = Query(None),
    mailbox: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    query = select(Email).where(Email.tenant_id == current_user.tenant_id)
    if mailbox:
        query = query.where(Email.mailbox_id == mailbox)
    result = await db.execute(query.order_by(Email.received_at.desc()).limit(limit))
    emails = list(result.scalars().all())
    linked_refs = await _linked_claim_refs(db, current_user.tenant_id, [email.id for email in emails])
    items = []
    for email in emails:
        if user:
            recipients = json.loads(email.to_addresses or "[]")
            copied = json.loads(email.cc_addresses or "[]")
            involved = ",".join([*recipients, *copied, email.from_address]).lower()
            if user.lower() not in involved:
                continue
        metadata = _email_metadata(email)
        items.append({
            "id": email.id,
            "subject": email.subject or "(Senza oggetto)",
            "senderEmail": email.from_address,
            "senderName": None,
            "date": email.received_at,
            "category": email.status,
            "sinistroRef": metadata.get("sinistroRef") or linked_refs.get(email.id),
            "direction": metadata.get("direction") or ("out" if email.status.startswith("outbound") or email.status == "scheduled" else "in"),
            "mailbox": email.mailbox_id,
            "isRead": metadata.get("isRead", True),
            **attachment_notice_fields(metadata),
        })
    return items


@router.get("/emails/mailboxes")
async def compat_list_mailboxes(
    user: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = await db.execute(
        select(Email).where(Email.tenant_id == current_user.tenant_id).order_by(Email.mailbox_id.asc())
    )
    grouped: dict[str, int] = {}
    for email in result.scalars().all():
        if user:
            recipients = json.loads(email.to_addresses or "[]")
            if user.lower() not in email.from_address.lower() and user.lower() not in ",".join(recipients).lower():
                continue
        mailbox_id = email.mailbox_id or "default"
        grouped[mailbox_id] = grouped.get(mailbox_id, 0) + 1
    return [
        {"id": mailbox_id, "name": mailbox_id, "unreadCount": 0, "totalCount": total}
        for mailbox_id, total in grouped.items()
    ]


@router.get("/emails/detail/{message_id}")
async def compat_email_detail(
    message_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = await db.execute(
        select(Email).where(
            Email.tenant_id == current_user.tenant_id,
            (Email.id == message_id) | (Email.message_id == message_id),
        )
    )
    email = result.scalar_one_or_none()
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    metadata = _email_metadata(email)
    linked_refs = await _linked_claim_refs(db, current_user.tenant_id, [email.id])
    return {
        "id": email.id,
        "subject": email.subject or "(Senza oggetto)",
        "senderEmail": email.from_address,
        "senderName": None,
        "recipients": json.loads(email.to_addresses or "[]"),
        "date": email.received_at,
        "bodyText": email.body_text,
        "bodyHtml": email.body_html,
        "category": email.status,
        "sinistroRef": metadata.get("sinistroRef") or linked_refs.get(email.id),
        "direction": metadata.get("direction") or ("out" if email.status.startswith("outbound") or email.status == "scheduled" else "in"),
        **attachment_notice_fields(metadata),
    }


@router.post("/emails/{message_id}/associate", status_code=status.HTTP_204_NO_CONTENT)
async def compat_associate_email(
    message_id: str,
    payload: ChatAssociateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    email_result = await db.execute(
        select(Email).where(
            Email.tenant_id == current_user.tenant_id,
            (Email.id == message_id) | (Email.message_id == message_id),
        ).with_for_update()
    )
    email = email_result.scalar_one_or_none()
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    claim = await _resolve_claim_or_404(db, current_user, payload.sinistroRef)

    existing = await db.execute(
        select(EmailClaimLink).where(
            EmailClaimLink.tenant_id == current_user.tenant_id,
            EmailClaimLink.email_id == email.id,
            EmailClaimLink.claim_id == claim.id,
        )
    )
    if not existing.scalar_one_or_none():
        db.add(EmailClaimLink(
            id=str(uuid.uuid4()),
            tenant_id=current_user.tenant_id,
            email_id=email.id,
            claim_id=claim.id,
            link_type="primary",
            created_by="hub_compat",
        ))
    metadata = _email_metadata(email)
    metadata["sinistroRef"] = claim.external_ref or claim.id
    metadata["match"] = "manuale"
    email.raw_headers = json.dumps(metadata)
    await EmailRoutingService.reroute_disabled_user_email(db, email, claim_ids=[claim.id])
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/emails/{message_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def compat_mark_email_read(
    message_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = await db.execute(
        select(Email).where(
            Email.tenant_id == current_user.tenant_id,
            (Email.id == message_id) | (Email.message_id == message_id),
        )
    )
    email = result.scalar_one_or_none()
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    email.status = "read"
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/emails/{message_id}/tag", status_code=status.HTTP_204_NO_CONTENT)
async def compat_tag_email(
    message_id: str,
    payload: dict,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = await db.execute(
        select(Email).where(
            Email.tenant_id == current_user.tenant_id,
            (Email.id == message_id) | (Email.message_id == message_id),
        )
    )
    email = result.scalar_one_or_none()
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    email.status = str(payload.get("category") or email.status)
    metadata = _email_metadata(email)
    if payload.get("sinistroRef"):
        metadata["sinistroRef"] = payload.get("sinistroRef")
    email.raw_headers = json.dumps(metadata)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/emails/send")
async def compat_send_email(
    payload: EmailSendRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    now = datetime.now(timezone.utc)
    mailbox = await GmailSyncService.mailbox_for_user(db, current_user.tenant_id, current_user.email)
    gmail_id = None
    if mailbox is not None:
        try:
            gmail_id = await GmailSyncService.send_message(
                db,
                mailbox,
                to=payload.to,
                cc=payload.cc,
                bcc=payload.bcc,
                subject=payload.subject,
                body=payload.body,
                is_html=payload.isHtml,
                thread_id=payload.replyToThreadId,
            )
            success, resend_message_id, error_message = True, gmail_id, None
        except Exception as exc:
            success, resend_message_id, error_message = False, None, str(exc)
        from_address = mailbox.email_address
        provider = "gmail"
    else:
        success, resend_message_id, error_message = await _send_email_via_resend(payload, current_user)
        from_address = _resolve_resend_from_address(payload, current_user)
        provider = "resend"
    metadata = {
        "accountId": payload.accountId,
        "to": payload.to,
        "cc": payload.cc or [],
        "bcc": payload.bcc or [],
        "direction": "out",
        "compat": True,
        "provider": provider,
        "sinistroRef": None,
        "isRead": True,
        "resendMessageId": resend_message_id if provider == "resend" else None,
        "gmailId": gmail_id,
        "error": error_message,
    }
    email = Email(
        id=str(uuid.uuid4()),
        tenant_id=current_user.tenant_id,
        message_id=(f"gmail:{gmail_id}" if gmail_id else resend_message_id) or f"{provider}-failed-{uuid.uuid4()}",
        thread_id=payload.replyToThreadId,
        from_address=from_address,
        to_addresses=json.dumps(payload.to),
        cc_addresses=json.dumps(payload.cc or []),
        subject=payload.subject,
        body_text=None if payload.isHtml else payload.body,
        body_html=payload.body if payload.isHtml else None,
        received_at=now,
        status="outbound_sent" if success else "outbound_failed",
        raw_headers=json.dumps(metadata),
        mailbox_id="SENT" if provider == "gmail" else payload.accountId,
        provider_id=gmail_id or resend_message_id or provider,
    )
    db.add(email)
    if success and current_user.tenant_id:
        await db.flush()
        found = await link_email_to_claims(db, current_user.tenant_id, email, payload.subject, payload.body)
        metadata["sinistroRef"] = found.sinistro_ref
        metadata["match"] = found.source
        email.raw_headers = json.dumps(metadata)
    await db.commit()
    return {"success": success, "message_id": resend_message_id, "error": error_message}


@router.post("/emails/schedule")
async def compat_schedule_email(
    payload: EmailScheduleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    metadata = {
        "accountId": payload.accountId,
        "to": payload.to,
        "cc": payload.cc or [],
        "sinistroRef": payload.sinistroRef,
        "direction": "out",
        "compat": True,
        "provider": "resend",
        "scheduledFor": payload.scheduledFor.isoformat(),
        "body": payload.body,
        "isHtml": False,
    }
    mailbox = await GmailSyncService.mailbox_for_user(db, current_user.tenant_id, current_user.email)
    if mailbox is not None:
        from_address = mailbox.email_address
        metadata["provider"] = "gmail"
    else:
        from_address = _resolve_resend_schedule_from_address(payload.accountId, current_user)
    email = Email(
        id=str(uuid.uuid4()),
        tenant_id=current_user.tenant_id,
        message_id=f"scheduled-{uuid.uuid4()}",
        thread_id=None,
        from_address=from_address,
        to_addresses=json.dumps(payload.to),
        cc_addresses=json.dumps(payload.cc or []),
        subject=payload.subject,
        body_text=payload.body,
        body_html=None,
        received_at=payload.scheduledFor,
        status="scheduled",
        raw_headers=json.dumps(metadata),
        mailbox_id=payload.accountId,
        provider_id="resend",
    )
    db.add(email)
    await db.commit()
    return {
        "id": email.id,
        "accountId": payload.accountId,
        "to": payload.to,
        "cc": payload.cc or [],
        "subject": payload.subject,
        "body": payload.body,
        "scheduledFor": payload.scheduledFor,
        "scheduledAt": payload.scheduledFor,
        "status": "pending",
        "sinistroRef": payload.sinistroRef,
        "sentAt": None,
        "errorMessage": None,
    }


@router.get("/emails/scheduled")
async def compat_scheduled_emails(
    accountId: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = await db.execute(
        select(Email).where(
            Email.tenant_id == current_user.tenant_id,
            Email.mailbox_id == accountId,
            Email.status == "scheduled",
        ).order_by(Email.received_at.asc())
    )
    items = []
    for email in result.scalars().all():
        metadata = _email_metadata(email)
        items.append({
            "id": email.id,
            "accountId": accountId,
            "to": json.loads(email.to_addresses or "[]"),
            "cc": json.loads(email.cc_addresses or "[]"),
            "subject": email.subject,
            "body": metadata.get("body") or email.body_text or email.body_html,
            "scheduledFor": email.received_at,
            "scheduledAt": email.received_at,
            "status": "pending",
            "sinistroRef": metadata.get("sinistroRef"),
            "sentAt": None,
            "errorMessage": None,
        })
    return items


@router.delete("/emails/scheduled/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def compat_cancel_scheduled_email(
    item_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    result = await db.execute(
        select(Email).where(
            Email.id == item_id,
            Email.tenant_id == current_user.tenant_id,
            Email.status == "scheduled",
        )
    )
    email = result.scalar_one_or_none()
    if not email:
        raise HTTPException(status_code=404, detail="Scheduled email not found")
    await db.delete(email)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/internal/events")
async def compat_internal_events(
    since: float = Query(0.0),
):
    return []

