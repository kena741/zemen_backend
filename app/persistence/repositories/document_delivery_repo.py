"""Repository for document deliveries and dispatches."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select

from app.domain.verification import DocumentDeliveryDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.document import AdminDocument, DocumentDelivery


class DocumentDeliveryRepository(BaseRepository[DocumentDelivery, DocumentDeliveryDomain]):
    model = DocumentDelivery

    def to_domain(
        self,
        entity: DocumentDelivery,
        document_title: str | None = None,
        document_category: str | None = None,
        file_name: str | None = None,
        storage_path: str | None = None,
    ) -> DocumentDeliveryDomain:
        return DocumentDeliveryDomain(
            id=entity.id,
            document_id=entity.document_id,
            recipient_type=entity.recipient_type,
            recipient_id=entity.recipient_id,
            sent_by=entity.sent_by,
            sent_at=entity.sent_at,
            delivery_type=entity.delivery_type,
            status=entity.status,
            note=entity.note,
            signed_document_url=entity.signed_document_url,
            rejection_reason=entity.rejection_reason,
            acknowledged_at=entity.acknowledged_at,
            responded_at=entity.responded_at,
            document_title=document_title,
            document_category=document_category,
            file_name=file_name,
            storage_path=storage_path,
        )

    async def _enrich(self, entity: DocumentDelivery) -> DocumentDeliveryDomain:
        doc_res = await self.session.execute(
            select(AdminDocument).where(AdminDocument.id == entity.document_id)
        )
        admin_doc = doc_res.scalar_one_or_none()
        return self.to_domain(
            entity,
            document_title=admin_doc.title if admin_doc else None,
            document_category=admin_doc.category if admin_doc else None,
            file_name=admin_doc.file_name if admin_doc else None,
            storage_path=admin_doc.storage_path if admin_doc else None,
        )

    async def list_for_recipient(
        self,
        recipient_type: str,
        recipient_id: UUID,
    ) -> list[DocumentDeliveryDomain]:
        stmt = (
            select(
                DocumentDelivery,
                AdminDocument.title.label("document_title"),
                AdminDocument.category.label("document_category"),
                AdminDocument.file_name.label("file_name"),
                AdminDocument.storage_path.label("storage_path"),
            )
            .outerjoin(AdminDocument, DocumentDelivery.document_id == AdminDocument.id)
            .where(
                DocumentDelivery.recipient_type == recipient_type,
                DocumentDelivery.recipient_id == recipient_id,
            )
            .order_by(DocumentDelivery.sent_at.desc())
        )
        res = await self.session.execute(stmt)
        return [
            self.to_domain(
                d,
                document_title=t,
                document_category=c,
                file_name=f,
                storage_path=sp,
            )
            for d, t, c, f, sp in res.all()
        ]

    async def get_for_recipient(
        self,
        delivery_id: UUID,
        recipient_type: str,
        recipient_id: UUID,
    ) -> DocumentDeliveryDomain | None:
        stmt = select(self.model).where(
            self.model.id == delivery_id,
            self.model.recipient_type == recipient_type,
            self.model.recipient_id == recipient_id,
        )
        entity = (await self.session.execute(stmt)).scalar_one_or_none()
        if entity is None:
            return None
        return await self._enrich(entity)

    async def create_delivery(
        self,
        document_id: UUID,
        recipient_type: str,
        recipient_id: UUID,
        sent_by: UUID | None,
        delivery_type: str = "keep_digital",
        note: str | None = None,
    ) -> DocumentDeliveryDomain:
        now = datetime.now(timezone.utc)
        delivery = DocumentDelivery(
            id=uuid4(),
            document_id=document_id,
            recipient_type=recipient_type,
            recipient_id=recipient_id,
            delivery_type=delivery_type,
            status="sent",
            note=note,
            sent_by=sent_by,
            sent_at=now,
        )
        self.session.add(delivery)
        await self.session.flush()
        return await self._enrich(delivery)

    async def mark_acknowledged(
        self,
        delivery_id: UUID,
        recipient_type: str,
        recipient_id: UUID,
    ) -> DocumentDeliveryDomain | None:
        stmt = select(self.model).where(
            self.model.id == delivery_id,
            self.model.recipient_type == recipient_type,
            self.model.recipient_id == recipient_id,
        )
        entity = (await self.session.execute(stmt)).scalar_one_or_none()
        if entity is None:
            return None
        now = datetime.now(timezone.utc)
        if entity.acknowledged_at is None:
            entity.acknowledged_at = now
        if entity.status == "sent":
            entity.status = "acknowledged"
        await self.session.flush()
        return await self._enrich(entity)

    async def submit_signed(
        self,
        delivery_id: UUID,
        recipient_type: str,
        recipient_id: UUID,
        signed_document_url: str,
    ) -> DocumentDeliveryDomain | None:
        stmt = select(self.model).where(
            self.model.id == delivery_id,
            self.model.recipient_type == recipient_type,
            self.model.recipient_id == recipient_id,
        )
        entity = (await self.session.execute(stmt)).scalar_one_or_none()
        if entity is None:
            return None
        now = datetime.now(timezone.utc)
        entity.signed_document_url = signed_document_url
        entity.responded_at = now
        if entity.acknowledged_at is None:
            entity.acknowledged_at = now
        entity.status = "signed_uploaded"
        entity.rejection_reason = None
        await self.session.flush()
        return await self._enrich(entity)

    async def review_signed(
        self,
        delivery_id: UUID,
        recipient_type: str,
        recipient_id: UUID,
        *,
        approved: bool,
        rejection_reason: str | None = None,
    ) -> DocumentDeliveryDomain | None:
        stmt = select(self.model).where(
            self.model.id == delivery_id,
            self.model.recipient_type == recipient_type,
            self.model.recipient_id == recipient_id,
        )
        entity = (await self.session.execute(stmt)).scalar_one_or_none()
        if entity is None:
            return None
        if approved:
            entity.status = "approved"
            entity.rejection_reason = None
        else:
            entity.status = "rejected"
            entity.rejection_reason = rejection_reason
        await self.session.flush()
        return await self._enrich(entity)
