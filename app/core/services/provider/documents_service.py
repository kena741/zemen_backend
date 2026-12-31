"""Provider verification documents, deliveries, and submission requests service."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from app.domain.document import DocumentTypeDomain
from app.domain.exceptions.provider import (
    DocumentDeliveryNotFoundError,
    DocumentDeliveryValidationError,
    ProviderDocumentNotFoundError,
    ProviderDocumentValidationError,
)
from app.domain.verification import (
    DocumentDeliveryDomain,
    ProviderDocumentRequestDomain,
    VerifyDocumentDomain,
)
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.provider_document_request_repo import (
    ProviderDocumentRequestRepository,
)
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.verify_document_repo import VerifyDocumentRepository


class ProviderDocumentService:
    """Service managing provider verification documents, deliveries, and admin requests."""

    def __init__(
        self,
        verify_repo: VerifyDocumentRepository,
        doc_type_repo: DocumentTypeRepository,
        provider_repo: ProviderRepository | None = None,
        delivery_repo: DocumentDeliveryRepository | None = None,
        request_repo: ProviderDocumentRequestRepository | None = None,
    ) -> None:
        self.verify_repo = verify_repo
        self.doc_type_repo = doc_type_repo
        self.provider_repo = provider_repo
        self.delivery_repo = delivery_repo
        self.request_repo = request_repo

    async def _validate_document_type(self, document_id: UUID) -> None:
        doc_type = await self.doc_type_repo.get_active_by_id(document_id)
        if doc_type is None:
            raise ProviderDocumentValidationError(
                f"Document type '{document_id}' does not exist or is inactive."
            )

    async def _sync_verified_subcategories(self, provider_id: UUID) -> None:
        if self.provider_repo is None:
            return
        approved_sub_ids = await self.verify_repo.get_approved_subcategory_ids(provider_id)
        await self.provider_repo.update_provider(
            provider_id,
            {"verified_subcategory_ids": approved_sub_ids},
        )

    async def list_catalog_documents(self) -> list[DocumentTypeDomain]:
        return await self.doc_type_repo.list_all_documents()

    async def list_provider_documents(self, provider_id: UUID) -> list[VerifyDocumentDomain]:
        return await self.verify_repo.list_by_provider(provider_id)

    async def submit_document(
        self,
        provider_id: UUID,
        document_id: UUID,
        document_image: str,
        provider_name: str | None = None,
        provider_email: str | None = None,
    ) -> VerifyDocumentDomain:
        await self._validate_document_type(document_id)
        result = await self.verify_repo.replace_document_for_provider(
            provider_id=provider_id,
            document_id=document_id,
            document_image=document_image,
            provider_name=provider_name,
            provider_email=provider_email,
        )
        if self.request_repo is not None:
            await self.request_repo.mark_submitted_for_document(
                provider_id=provider_id,
                document_id=document_id,
                verify_document_id=result.id,
            )
        await self._sync_verified_subcategories(provider_id)
        return result

    async def submit_documents(
        self,
        provider_id: UUID,
        documents: Sequence[tuple[UUID, str]],
        provider_name: str | None = None,
        provider_email: str | None = None,
    ) -> list[VerifyDocumentDomain]:
        for document_id, _ in documents:
            await self._validate_document_type(document_id)

        out: list[VerifyDocumentDomain] = []
        for document_id, document_image in documents:
            item = await self.verify_repo.replace_document_for_provider(
                provider_id=provider_id,
                document_id=document_id,
                document_image=document_image,
                provider_name=provider_name,
                provider_email=provider_email,
            )
            if self.request_repo is not None:
                await self.request_repo.mark_submitted_for_document(
                    provider_id=provider_id,
                    document_id=document_id,
                    verify_document_id=item.id,
                )
            out.append(item)
        await self._sync_verified_subcategories(provider_id)
        return out

    async def delete_document(self, provider_id: UUID, doc_id: UUID) -> None:
        deleted = await self.verify_repo.delete_by_provider_and_doc_id(provider_id, doc_id)
        if not deleted:
            raise ProviderDocumentNotFoundError(doc_id)
        await self._sync_verified_subcategories(provider_id)

    # ---------------- Document Deliveries (Digital Keep & Agreements) ----------------

    async def list_deliveries(self, provider_id: UUID) -> list[DocumentDeliveryDomain]:
        assert self.delivery_repo is not None
        return await self.delivery_repo.list_for_recipient("provider", provider_id)

    async def acknowledge_delivery(
        self, provider_id: UUID, delivery_id: UUID
    ) -> DocumentDeliveryDomain:
        assert self.delivery_repo is not None
        updated = await self.delivery_repo.mark_acknowledged(
            delivery_id=delivery_id,
            recipient_type="provider",
            recipient_id=provider_id,
        )
        if updated is None:
            raise DocumentDeliveryNotFoundError(delivery_id)
        return updated

    async def upload_signed_delivery(
        self,
        provider_id: UUID,
        delivery_id: UUID,
        signed_document_url: str,
    ) -> DocumentDeliveryDomain:
        assert self.delivery_repo is not None
        existing = await self.delivery_repo.get_for_recipient(
            delivery_id=delivery_id,
            recipient_type="provider",
            recipient_id=provider_id,
        )
        if existing is None:
            raise DocumentDeliveryNotFoundError(delivery_id)
        if existing.delivery_type != "signature_required":
            raise DocumentDeliveryValidationError(
                "This document delivery does not require a signed upload."
            )
        updated = await self.delivery_repo.submit_signed(
            delivery_id=delivery_id,
            recipient_type="provider",
            recipient_id=provider_id,
            signed_document_url=signed_document_url,
        )
        assert updated is not None
        return updated

    # ---------------- Document Submission Requests ----------------

    async def list_document_requests(
        self, provider_id: UUID, status: str | None = "pending"
    ) -> list[ProviderDocumentRequestDomain]:
        assert self.request_repo is not None
        return await self.request_repo.list_for_provider(provider_id, status=status)
