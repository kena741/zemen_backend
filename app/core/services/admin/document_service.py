"""Core service for Document types and Internal documents."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from app.config import settings
from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.core.storage.gcs import GCSStorageService, storage_service
from app.domain.document import AdminInternalDocumentDomain, DocumentTypeDomain
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.internal_document_repo import AdminInternalDocumentRepository
from app.persistence.sqlalchemy.models.document import AdminDocument, Document

logger = logging.getLogger(__name__)


class DocumentAdminService:
    def __init__(
        self,
        document_repo: DocumentTypeRepository,
        internal_repo: AdminInternalDocumentRepository,
        audit_service: AdminAuditService,
        storage: GCSStorageService | None = None,
    ) -> None:
        self.document_repo = document_repo
        self.internal_repo = internal_repo
        self.audit_service = audit_service
        self.storage = storage or storage_service

    # --- Document Types ------------------------------------------------------

    async def list_document_types(self) -> list[DocumentTypeDomain]:
        return await self.document_repo.list_all_documents()

    async def get_document_type(self, doc_id: UUID) -> DocumentTypeDomain:
        d = await self.document_repo.get_by_id(doc_id)
        if not d:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document type not found")
        return d

    async def create_document_type(
        self,
        name: str,
        active: bool = True,
        description: str | None = None,
        ctx: AdminContext | None = None,
    ) -> DocumentTypeDomain:
        entity = Document(
            id=uuid4(),
            name=name,
            active=active,
            description=description,
        )
        domain = await self.document_repo.create(entity)
        await self.audit_service.log_action(
            action="document_type.create",
            resource_type="document",
            resource_id=str(domain.id),
            summary=f"Created document type '{name}'",
            ctx=ctx,
        )
        return domain

    async def update_document_type(
        self,
        doc_id: UUID,
        updates: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> DocumentTypeDomain:
        await self.get_document_type(doc_id)
        clean = {k: v for k, v in updates.items() if v is not None}
        updated = await self.document_repo.update(doc_id, clean)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document type not found")

        await self.audit_service.log_action(
            action="document_type.update",
            resource_type="document",
            resource_id=str(doc_id),
            summary=f"Updated document type {doc_id}",
            metadata=clean,
            ctx=ctx,
        )
        return updated

    async def delete_document_type(self, doc_id: UUID, ctx: AdminContext | None = None) -> None:
        await self.get_document_type(doc_id)
        await self.document_repo.delete(doc_id)
        await self.audit_service.log_action(
            action="document_type.delete",
            resource_type="document",
            resource_id=str(doc_id),
            summary=f"Deleted document type {doc_id}",
            ctx=ctx,
        )

    # --- Internal Documents --------------------------------------------------

    @staticmethod
    def _can_preview_internal_document(ctx: AdminContext | None) -> bool:
        if ctx is None:
            return True
        return ctx.role in {"super_admin", "superadmin"} or "*" in ctx.permissions

    async def _build_preview_url(
        self,
        storage_path: str,
        ctx: AdminContext | None = None,
    ) -> str | None:
        if not storage_path or not self._can_preview_internal_document(ctx):
            return None

        if storage_path.startswith(("http://", "https://")):
            public_prefix = f"{settings.GCS_PUBLIC_URL_BASE.rstrip('/')}/"
            if not storage_path.startswith(public_prefix):
                return storage_path
            bucket_name, dest_path = self.storage.parse_url(storage_path)
        else:
            bucket_name = settings.GCS_ADMIN_DOCS_BUCKET
            dest_path = storage_path.lstrip("/")

        if not dest_path:
            return None

        try:
            return await self.storage.generate_signed_url_async(
                destination_path=dest_path,
                bucket_name=bucket_name,
                expiration_minutes=60,
            )
        except Exception as exc:
            logger.warning("Failed to generate GCS signed URL for %s/%s: %s", bucket_name, dest_path, exc)
            return None

    async def _delete_gcs_object_best_effort(self, storage_path: str) -> None:
        if not storage_path:
            return
        try:
            if storage_path.startswith(("http://", "https://")):
                public_prefix = f"{settings.GCS_PUBLIC_URL_BASE.rstrip('/')}/"
                if storage_path.startswith(public_prefix):
                    await self.storage.delete_by_public_url_async(storage_path)
                return
            await self.storage.delete_file_async(
                destination_path=storage_path.lstrip("/"),
                bucket_name=settings.GCS_ADMIN_DOCS_BUCKET,
            )
        except Exception as exc:
            logger.warning("Failed to delete GCS object '%s': %s", storage_path, exc)

    async def list_internal_documents(
        self,
        ctx: AdminContext | None = None,
    ) -> list[AdminInternalDocumentDomain]:
        docs = await self.internal_repo.list_all_internal()
        for d in docs:
            d.preview_url = await self._build_preview_url(d.storage_path, ctx=ctx)
        return docs

    async def get_internal_document(
        self,
        doc_id: UUID,
        ctx: AdminContext | None = None,
    ) -> AdminInternalDocumentDomain:
        doc = await self.internal_repo.get_by_id(doc_id)
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Internal document not found")
        doc.preview_url = await self._build_preview_url(doc.storage_path, ctx=ctx)
        return doc

    async def create_internal_document(
        self,
        title: str,
        file_name: str,
        storage_path: str,
        category: str = "other",
        mime_type: str = "application/pdf",
        uploaded_by: UUID | None = None,
        ctx: AdminContext | None = None,
    ) -> AdminInternalDocumentDomain:
        now = datetime.now(timezone.utc)
        entity = AdminDocument(
            id=uuid4(),
            title=title,
            category=category,
            file_name=file_name,
            storage_path=storage_path,
            mime_type=mime_type,
            uploaded_by=uploaded_by or (ctx.admin_id if ctx else None),
            created_at=now,
            updated_at=now,
        )
        domain = await self.internal_repo.create(entity)
        domain.preview_url = await self._build_preview_url(domain.storage_path, ctx=ctx)

        await self.audit_service.log_action(
            action="internal_document.upload",
            resource_type="admin_document",
            resource_id=str(domain.id),
            summary=f"Uploaded internal document '{title}' ({file_name})",
            metadata={"category": category, "storage_path": storage_path},
            ctx=ctx,
        )
        return domain

    async def delete_internal_document(self, doc_id: UUID, ctx: AdminContext | None = None) -> None:
        doc = await self.get_internal_document(doc_id, ctx=ctx)
        await self.internal_repo.delete(doc_id)
        await self._delete_gcs_object_best_effort(doc.storage_path)
        await self.audit_service.log_action(
            action="internal_document.delete",
            resource_type="admin_document",
            resource_id=str(doc_id),
            summary=f"Deleted internal document {doc_id}",
            ctx=ctx,
        )

