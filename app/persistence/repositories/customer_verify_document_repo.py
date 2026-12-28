"""Repository for customer verification documents persistence and queries."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update

from app.domain.verification import CustomerVerifyDocumentDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.document import CustomerVerifyDocument, Document


class CustomerVerifyDocumentRepository(
    BaseRepository[CustomerVerifyDocument, CustomerVerifyDocumentDomain]
):
    model = CustomerVerifyDocument

    def to_domain(
        self,
        entity: CustomerVerifyDocument,
        document_name: str | None = None,
    ) -> CustomerVerifyDocumentDomain:
        return CustomerVerifyDocumentDomain(
            id=entity.id,
            customer_id=entity.customer_id,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            customer_name=entity.customer_name,
            customer_email=entity.customer_email,
            document_id=entity.document_id,
            document_image=entity.document_image,
            is_verify=entity.is_verify,
            rejection_reason=entity.rejection_reason,
            document_name=document_name,
        )

    async def get_enriched_by_id(self, doc_id: UUID) -> CustomerVerifyDocumentDomain | None:
        stmt = (
            select(
                CustomerVerifyDocument,
                Document.name.label("document_name"),
            )
            .outerjoin(Document, CustomerVerifyDocument.document_id == Document.id)
            .where(CustomerVerifyDocument.id == doc_id)
        )
        row = (await self.session.execute(stmt)).first()
        if not row:
            return None
        vd, doc_name = row
        return self.to_domain(vd, document_name=doc_name)

    async def list_by_customer(self, customer_id: UUID) -> list[CustomerVerifyDocumentDomain]:
        stmt = (
            select(
                CustomerVerifyDocument,
                Document.name.label("document_name"),
            )
            .outerjoin(Document, CustomerVerifyDocument.document_id == Document.id)
            .where(CustomerVerifyDocument.customer_id == customer_id)
            .order_by(CustomerVerifyDocument.created_at.desc())
        )
        res = await self.session.execute(stmt)
        return [self.to_domain(vd, document_name=doc_name) for vd, doc_name in res.all()]

    async def replace_document_for_customer(
        self,
        customer_id: UUID,
        document_id: UUID,
        document_image: str,
        customer_name: str | None = None,
        customer_email: str | None = None,
    ) -> CustomerVerifyDocumentDomain:
        now = datetime.now(timezone.utc)
        await self.session.execute(
            delete(self.model).where(
                self.model.customer_id == customer_id,
                self.model.document_id == document_id,
            )
        )
        new_doc = CustomerVerifyDocument(
            id=uuid4(),
            customer_id=customer_id,
            document_id=document_id,
            document_image=document_image,
            customer_name=customer_name,
            customer_email=customer_email,
            is_verify=None,
            rejection_reason=None,
            created_at=now,
            updated_at=now,
        )
        self.session.add(new_doc)
        await self.session.flush()
        enriched = await self.get_enriched_by_id(new_doc.id)
        return enriched or self.to_domain(new_doc)

    async def delete_by_customer_and_doc_id(self, customer_id: UUID, doc_id: UUID) -> bool:
        stmt = (
            delete(self.model)
            .where(self.model.customer_id == customer_id)
            .where((self.model.id == doc_id) | (self.model.document_id == doc_id))
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        return res.rowcount > 0

    async def update_verification_status(
        self,
        doc_id: UUID,
        is_verify: bool | None,
        rejection_reason: str | None = None,
    ) -> CustomerVerifyDocumentDomain | None:
        now = datetime.now(timezone.utc)
        stmt = (
            update(self.model)
            .where(self.model.id == doc_id)
            .values(
                is_verify=is_verify,
                rejection_reason=rejection_reason,
                updated_at=now,
            )
            .returning(self.model.id)
        )
        updated_id = (await self.session.execute(stmt)).scalar_one_or_none()
        if updated_id is None:
            return None
        await self.session.flush()
        return await self.get_enriched_by_id(updated_id)
