"""Repository for admin-to-provider verification document submission requests."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select, update

from app.domain.verification import ProviderDocumentRequestDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.document import Document, ProviderDocumentRequest


class ProviderDocumentRequestRepository(
    BaseRepository[ProviderDocumentRequest, ProviderDocumentRequestDomain]
):
    model = ProviderDocumentRequest

    def to_domain(
        self,
        entity: ProviderDocumentRequest,
        document_name: str | None = None,
        document_description: str | None = None,
    ) -> ProviderDocumentRequestDomain:
        return ProviderDocumentRequestDomain(
            id=entity.id,
            provider_id=entity.provider_id,
            document_id=entity.document_id,
            requested_by=entity.requested_by,
            note=entity.note,
            status=entity.status,
            verify_document_id=entity.verify_document_id,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            document_name=document_name,
            document_description=document_description,
        )

    async def list_for_provider(
        self,
        provider_id: UUID,
        status: str | None = None,
    ) -> list[ProviderDocumentRequestDomain]:
        stmt = (
            select(
                ProviderDocumentRequest,
                Document.name.label("document_name"),
                Document.description.label("document_description"),
            )
            .outerjoin(Document, ProviderDocumentRequest.document_id == Document.id)
            .where(ProviderDocumentRequest.provider_id == provider_id)
        )
        if status is not None:
            stmt = stmt.where(ProviderDocumentRequest.status == status)
        stmt = stmt.order_by(ProviderDocumentRequest.created_at.desc())

        res = await self.session.execute(stmt)
        return [
            self.to_domain(req, document_name=doc_name, document_description=doc_desc)
            for req, doc_name, doc_desc in res.all()
        ]

    async def create_request(
        self,
        provider_id: UUID,
        document_id: UUID,
        requested_by: UUID | None = None,
        note: str | None = None,
    ) -> ProviderDocumentRequestDomain:
        now = datetime.now(timezone.utc)
        entity = ProviderDocumentRequest(
            id=uuid4(),
            provider_id=provider_id,
            document_id=document_id,
            requested_by=requested_by,
            note=note,
            status="pending",
            created_at=now,
            updated_at=now,
        )
        self.session.add(entity)
        await self.session.flush()

        doc = (
            await self.session.execute(select(Document).where(Document.id == document_id))
        ).scalar_one_or_none()
        return self.to_domain(
            entity,
            document_name=doc.name if doc else None,
            document_description=doc.description if doc else None,
        )

    async def mark_submitted_for_document(
        self,
        provider_id: UUID,
        document_id: UUID,
        verify_document_id: UUID,
    ) -> int:
        now = datetime.now(timezone.utc)
        stmt = (
            update(self.model)
            .where(
                self.model.provider_id == provider_id,
                self.model.document_id == document_id,
                self.model.status == "pending",
            )
            .values(
                status="submitted",
                verify_document_id=verify_document_id,
                updated_at=now,
            )
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        return int(res.rowcount or 0)
