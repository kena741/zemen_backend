"""Repository for Document Types."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.domain.document import DocumentTypeDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.document import Document


class DocumentTypeRepository(BaseRepository[Document, DocumentTypeDomain]):
    model = Document

    def to_domain(self, entity: Document) -> DocumentTypeDomain:
        return DocumentTypeDomain(
            id=entity.id,
            name=entity.name or "Document",
            active=entity.active,
            description=entity.description,
        )

    async def list_all_documents(self) -> list[DocumentTypeDomain]:
        stmt = select(self.model).order_by(self.model.name.asc().nullslast())
        res = await self.session.execute(stmt)
        return [self.to_domain(d) for d in res.scalars().all()]

    async def get_active_by_id(self, document_id: UUID) -> DocumentTypeDomain | None:
        stmt = select(self.model).where(
            self.model.id == document_id,
            self.model.active.is_(True),
        )
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        return self.to_domain(entity) if entity else None

