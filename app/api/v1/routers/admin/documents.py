"""Admin Document Types and Internal Documents API router."""

from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.api.v1.schemas.admin.requests.documents import (
    CreateDocumentTypeRequest,
    CreateInternalDocumentRequest,
    UpdateDocumentTypeRequest,
)
from app.api.v1.schemas.admin.responses.documents import (
    AdminInternalDocumentListResponse,
    AdminInternalDocumentResponseItem,
    AdminInternalDocumentSingleResponse,
    DocumentTypeListResponse,
    DocumentTypeResponseItem,
    DocumentTypeSingleResponse,
)
from app.config import settings
from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.document_service import DocumentAdminService
from app.core.storage.gcs import storage_service
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.internal_document_repo import AdminInternalDocumentRepository
from app.persistence.sqlalchemy.deps import get_db

logger = logging.getLogger(__name__)

_ADMIN_DOCUMENT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_ALLOWED_CATEGORIES = {"agreement", "policy", "other"}

router = APIRouter(prefix="/admin", tags=["admin-documents"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadDocuments = Annotated[AdminContext, Depends(require_admin_permission("documents:read"))]
CanWriteDocuments = Annotated[AdminContext, Depends(require_admin_permission("documents:write"))]


def _get_document_service(db: AsyncSession) -> DocumentAdminService:
    doc_repo = DocumentTypeRepository(db)
    internal_repo = AdminInternalDocumentRepository(db)
    audit_repo = ActivityLogRepository(db)
    audit_service = AdminAuditService(audit_repo)

    return DocumentAdminService(
        document_repo=doc_repo,
        internal_repo=internal_repo,
        audit_service=audit_service,
    )


# --- Document Types (`documents` table) ---------------------------------------


@router.get(
    "/documents",
    response_model=DocumentTypeListResponse,
    operation_id="admin_documents_list_types",
    summary="List all document types ordered by name",
)
async def list_document_types(_: CanReadDocuments, db: Db) -> DocumentTypeListResponse:
    service = _get_document_service(db)
    items = await service.list_document_types()
    return DocumentTypeListResponse(data=[DocumentTypeResponseItem.model_validate(i) for i in items])


@router.post(
    "/documents",
    response_model=DocumentTypeSingleResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_documents_create_type",
    summary="Create a new document type",
)
async def create_document_type(
    body: CreateDocumentTypeRequest,
    ctx: CanWriteDocuments,
    db: Db,
) -> DocumentTypeSingleResponse:
    service = _get_document_service(db)
    created = await service.create_document_type(
        name=body.name,
        active=body.active,
        description=body.description,
        ctx=ctx,
    )
    return DocumentTypeSingleResponse(data=DocumentTypeResponseItem.model_validate(created))


@router.patch(
    "/documents/{document_id}",
    response_model=DocumentTypeSingleResponse,
    operation_id="admin_documents_update_type_path",
    summary="Update document type by path id",
)
async def update_document_type_path(
    document_id: UUID,
    body: UpdateDocumentTypeRequest,
    ctx: CanWriteDocuments,
    db: Db,
) -> DocumentTypeSingleResponse:
    service = _get_document_service(db)
    updated = await service.update_document_type(
        doc_id=document_id,
        updates=body.model_dump(exclude_unset=True, exclude={"id"}),
        ctx=ctx,
    )
    return DocumentTypeSingleResponse(data=DocumentTypeResponseItem.model_validate(updated))


@router.patch(
    "/documents",
    response_model=DocumentTypeSingleResponse,
    operation_id="admin_documents_update_type_body",
    summary="Update document type by body id",
)
async def update_document_type_body(
    body: UpdateDocumentTypeRequest,
    ctx: CanWriteDocuments,
    db: Db,
) -> DocumentTypeSingleResponse:
    if not body.id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="id is required in body")
    service = _get_document_service(db)
    updated = await service.update_document_type(
        doc_id=body.id,
        updates=body.model_dump(exclude_unset=True, exclude={"id"}),
        ctx=ctx,
    )
    return DocumentTypeSingleResponse(data=DocumentTypeResponseItem.model_validate(updated))


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_200_OK,
    operation_id="admin_documents_delete_type_path",
    summary="Delete document type by path id",
)
async def delete_document_type_path(
    document_id: UUID,
    ctx: CanWriteDocuments,
    db: Db,
) -> dict[str, bool]:
    service = _get_document_service(db)
    await service.delete_document_type(doc_id=document_id, ctx=ctx)
    return {"ok": True}


# --- Admin Internal Documents (`admin_documents` table) -----------------------


@router.get(
    "/internal-documents",
    response_model=AdminInternalDocumentListResponse,
    operation_id="admin_internal_documents_list",
    summary="List internal documents library with preview URLs",
)
async def list_internal_documents(ctx: CanReadDocuments, db: Db) -> AdminInternalDocumentListResponse:
    service = _get_document_service(db)
    items = await service.list_internal_documents(ctx=ctx)
    return AdminInternalDocumentListResponse(
        documents=[AdminInternalDocumentResponseItem.model_validate(i) for i in items]
    )


@router.post(
    "/internal-documents",
    response_model=AdminInternalDocumentSingleResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_internal_documents_create",
    summary="Upload or register an internal document record",
)
async def create_internal_document(
    request: Request,
    ctx: CanWriteDocuments,
    db: Db,
) -> AdminInternalDocumentSingleResponse:
    service = _get_document_service(db)
    content_type = (request.headers.get("content-type") or "").lower()

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        raw_title = form.get("title")
        title = raw_title.strip() if isinstance(raw_title, str) else ""
        if not title:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="title is required",
            )

        raw_category = form.get("category")
        category = (raw_category.strip() if isinstance(raw_category, str) and raw_category.strip() else "other")
        if category not in _ALLOWED_CATEGORIES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"category must be one of: {', '.join(sorted(_ALLOWED_CATEGORIES))}",
            )

        file_field = form.get("file")
        if not isinstance(file_field, StarletteUploadFile):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="file is required",
            )

        file_name = (file_field.filename or "document.pdf").strip() or "document.pdf"
        file_mime = (file_field.content_type or "").lower()
        is_pdf_mime = file_mime in {"application/pdf", "application/x-pdf"}
        is_generic_pdf = file_mime in {"", "application/octet-stream"} and file_name.lower().endswith(".pdf")
        if not (is_pdf_mime or is_generic_pdf):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only PDF files are supported",
            )

        content = await file_field.read()
        if not content:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Uploaded file is empty",
            )
        if len(content) > _ADMIN_DOCUMENT_MAX_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="File exceeds maximum allowed size of 10MB",
            )

        dest_path = f"library/{uuid4()}.pdf"
        await storage_service.upload_bytes_async(
            data=content,
            destination_path=dest_path,
            bucket_name=settings.GCS_ADMIN_DOCS_BUCKET,
            content_type="application/pdf",
        )
        try:
            created = await service.create_internal_document(
                title=title,
                file_name=file_name,
                storage_path=dest_path,
                category=category,
                mime_type="application/pdf",
                ctx=ctx,
            )
        except Exception:
            try:
                await storage_service.delete_file_async(
                    destination_path=dest_path,
                    bucket_name=settings.GCS_ADMIN_DOCS_BUCKET,
                )
            except Exception as cleanup_exc:
                logger.warning("Failed to clean up GCS object '%s': %s", dest_path, cleanup_exc)
            raise

        return AdminInternalDocumentSingleResponse(
            document=AdminInternalDocumentResponseItem.model_validate(created)
        )

    try:
        raw_body = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid JSON payload",
        ) from exc

    try:
        body = CreateInternalDocumentRequest.model_validate(raw_body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc

    created = await service.create_internal_document(
        title=body.title,
        file_name=body.file_name,
        storage_path=body.storage_path,
        category=body.category,
        mime_type=body.mime_type,
        ctx=ctx,
    )
    return AdminInternalDocumentSingleResponse(
        document=AdminInternalDocumentResponseItem.model_validate(created)
    )


@router.get(
    "/internal-documents/{document_id}",
    response_model=AdminInternalDocumentSingleResponse,
    operation_id="admin_internal_documents_get",
    summary="Get internal document details by ID",
)
async def get_internal_document(
    document_id: UUID,
    ctx: CanReadDocuments,
    db: Db,
) -> AdminInternalDocumentSingleResponse:
    service = _get_document_service(db)
    doc = await service.get_internal_document(doc_id=document_id, ctx=ctx)
    return AdminInternalDocumentSingleResponse(
        document=AdminInternalDocumentResponseItem.model_validate(doc)
    )


@router.delete(
    "/internal-documents/{document_id}",
    status_code=status.HTTP_200_OK,
    operation_id="admin_internal_documents_delete",
    summary="Delete internal document by ID",
)
async def delete_internal_document(
    document_id: UUID,
    ctx: CanWriteDocuments,
    db: Db,
) -> dict[str, bool]:
    service = _get_document_service(db)
    await service.delete_internal_document(doc_id=document_id, ctx=ctx)
    return {"ok": True}

