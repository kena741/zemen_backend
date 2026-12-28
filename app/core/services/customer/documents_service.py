"""Customer verification documents, deliveries, and submission requests service."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from app.domain.exceptions.customer import (
    CustomerDocumentNotFoundError,
    CustomerDocumentValidationError,
)
from app.domain.exceptions.provider import (
    DocumentDeliveryNotFoundError,
    DocumentDeliveryValidationError,
)
from app.domain.verification import (
    CustomerDocumentRequestDomain,
    CustomerVerifyDocumentDomain,
    DocumentDeliveryDomain,
)
from app.persistence.repositories.customer_document_request_repo import (
    CustomerDocumentRequestRepository,
)
from app.persistence.repositories.customer_verify_document_repo import (
    CustomerVerifyDocumentRepository,
)
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository


class CustomerDocumentService:
    """Service managing customer verification documents, deliveries, and admin requests."""

    def __init__(
        self,
        verify_repo: CustomerVerifyDocumentRepository,
        doc_type_repo: DocumentTypeRepository,
        delivery_repo: DocumentDeliveryRepository | None = None,
        request_repo: CustomerDocumentRequestRepository | None = None,
    ) -> None:
        self.verify_repo = verify_repo
        self.doc_type_repo = doc_type_repo
        self.delivery_repo = delivery_repo
        self.request_repo = request_repo

    async def _validate_document_type(self, document_id: UUID) -> None:
        doc_type = await self.doc_type_repo.get_active_by_id(document_id)
        if doc_type is None:
            raise CustomerDocumentValidationError(
                f"Document type '{document_id}' does not exist or is inactive."
            )

    async def list_customer_documents(self, customer_id: UUID) -> list[CustomerVerifyDocumentDomain]:
        return await self.verify_repo.list_by_customer(customer_id)

    async def submit_documents(
        self,
        customer_id: UUID,
        documents: Sequence[tuple[UUID, str]],
        customer_name: str | None = None,
        customer_email: str | None = None,
    ) -> list[CustomerVerifyDocumentDomain]:
        for document_id, _ in documents:
            await self._validate_document_type(document_id)

        out: list[CustomerVerifyDocumentDomain] = []
        for document_id, document_image in documents:
            item = await self.verify_repo.replace_document_for_customer(
                customer_id=customer_id,
                document_id=document_id,
                document_image=document_image,
                customer_name=customer_name,
                customer_email=customer_email,
            )
            if self.request_repo is not None:
                await self.request_repo.mark_submitted_for_document(
                    customer_id=customer_id,
                    document_id=document_id,
                    verify_document_id=item.id,
                )
            out.append(item)
        return out

    async def delete_document(self, customer_id: UUID, doc_id: UUID) -> None:
        deleted = await self.verify_repo.delete_by_customer_and_doc_id(customer_id, doc_id)
        if not deleted:
            raise CustomerDocumentNotFoundError(doc_id)

    # ---------------- Document Deliveries (Digital Keep & Agreements) ----------------

    async def list_deliveries(self, customer_id: UUID) -> list[DocumentDeliveryDomain]:
        assert self.delivery_repo is not None
        return await self.delivery_repo.list_for_recipient("customer", customer_id)

    async def acknowledge_delivery(
        self, customer_id: UUID, delivery_id: UUID
    ) -> DocumentDeliveryDomain:
        assert self.delivery_repo is not None
        updated = await self.delivery_repo.mark_acknowledged(
            delivery_id=delivery_id,
            recipient_type="customer",
            recipient_id=customer_id,
        )
        if updated is None:
            raise DocumentDeliveryNotFoundError(delivery_id)
        return updated

    async def upload_signed_delivery(
        self,
        customer_id: UUID,
        delivery_id: UUID,
        signed_document_url: str,
    ) -> DocumentDeliveryDomain:
        assert self.delivery_repo is not None
        existing = await self.delivery_repo.get_for_recipient(
            delivery_id=delivery_id,
            recipient_type="customer",
            recipient_id=customer_id,
        )
        if existing is None:
            raise DocumentDeliveryNotFoundError(delivery_id)
        if existing.delivery_type != "signature_required":
            raise DocumentDeliveryValidationError(
                "This document delivery does not require a signed upload."
            )
        updated = await self.delivery_repo.submit_signed(
            delivery_id=delivery_id,
            recipient_type="customer",
            recipient_id=customer_id,
            signed_document_url=signed_document_url,
        )
        assert updated is not None
        return updated

    # ---------------- Document Submission Requests ----------------

    async def list_document_requests(
        self, customer_id: UUID, status: str | None = "pending"
    ) -> list[CustomerDocumentRequestDomain]:
        assert self.request_repo is not None
        return await self.request_repo.list_for_customer(customer_id, status=status)
