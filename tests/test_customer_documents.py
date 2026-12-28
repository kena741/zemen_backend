"""Unit tests for CustomerDocumentService."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.services.customer.documents_service import CustomerDocumentService
from app.domain.document import DocumentTypeDomain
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


def _make_doc(customer_id, document_id, verify_id=None) -> CustomerVerifyDocumentDomain:
    return CustomerVerifyDocumentDomain(
        id=verify_id or uuid4(),
        customer_id=customer_id,
        created_at=datetime.now(timezone.utc),
        document_id=document_id,
        document_image="https://cdn.example.com/id.jpg",
        is_verify=None,
        document_name="National ID",
    )


def _make_delivery(customer_id, delivery_type="keep_digital", status="sent") -> DocumentDeliveryDomain:
    return DocumentDeliveryDomain(
        id=uuid4(),
        document_id=uuid4(),
        recipient_type="customer",
        recipient_id=customer_id,
        sent_by=uuid4(),
        sent_at=datetime.now(timezone.utc),
        delivery_type=delivery_type,
        status=status,
    )


class TestCustomerDocumentService:
    @pytest.fixture
    def repos(self):
        verify_repo = MagicMock()
        verify_repo.list_by_customer = AsyncMock()
        verify_repo.replace_document_for_customer = AsyncMock()
        verify_repo.delete_by_customer_and_doc_id = AsyncMock()

        doc_type_repo = MagicMock()
        doc_type_repo.get_active_by_id = AsyncMock()

        delivery_repo = MagicMock()
        delivery_repo.list_for_recipient = AsyncMock()
        delivery_repo.mark_acknowledged = AsyncMock()
        delivery_repo.get_for_recipient = AsyncMock()
        delivery_repo.submit_signed = AsyncMock()

        request_repo = MagicMock()
        request_repo.list_for_customer = AsyncMock()
        request_repo.mark_submitted_for_document = AsyncMock()

        return verify_repo, doc_type_repo, delivery_repo, request_repo

    @pytest.mark.asyncio
    async def test_submit_documents_validates_type_and_marks_request_submitted(self, repos):
        verify_repo, doc_type_repo, delivery_repo, request_repo = repos
        cid, doc_type_id = uuid4(), uuid4()
        created = _make_doc(cid, doc_type_id)

        doc_type_repo.get_active_by_id.return_value = DocumentTypeDomain(
            id=doc_type_id, name="National ID", active=True
        )
        verify_repo.replace_document_for_customer.return_value = created

        svc = CustomerDocumentService(verify_repo, doc_type_repo, delivery_repo, request_repo)
        rows = await svc.submit_documents(
            customer_id=cid,
            documents=[(doc_type_id, "https://cdn.example.com/id.jpg")],
            customer_name="Abebe",
        )

        assert len(rows) == 1
        assert rows[0].id == created.id
        verify_repo.replace_document_for_customer.assert_awaited_once()
        request_repo.mark_submitted_for_document.assert_awaited_once_with(
            customer_id=cid,
            document_id=doc_type_id,
            verify_document_id=created.id,
        )

    @pytest.mark.asyncio
    async def test_submit_documents_rejects_inactive_or_missing_type(self, repos):
        verify_repo, doc_type_repo, delivery_repo, request_repo = repos
        doc_type_repo.get_active_by_id.return_value = None

        svc = CustomerDocumentService(verify_repo, doc_type_repo, delivery_repo, request_repo)
        with pytest.raises(CustomerDocumentValidationError):
            await svc.submit_documents(
                customer_id=uuid4(),
                documents=[(uuid4(), "https://cdn.example.com/id.jpg")],
            )
        verify_repo.replace_document_for_customer.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_document_not_found_raises(self, repos):
        verify_repo, doc_type_repo, delivery_repo, request_repo = repos
        verify_repo.delete_by_customer_and_doc_id.return_value = False

        svc = CustomerDocumentService(verify_repo, doc_type_repo, delivery_repo, request_repo)
        with pytest.raises(CustomerDocumentNotFoundError):
            await svc.delete_document(uuid4(), uuid4())

    @pytest.mark.asyncio
    async def test_deliveries_and_signed_upload_validation(self, repos):
        verify_repo, doc_type_repo, delivery_repo, request_repo = repos
        cid = uuid4()
        keep_deliv = _make_delivery(cid, delivery_type="keep_digital")
        sign_deliv = _make_delivery(cid, delivery_type="signature_required")

        svc = CustomerDocumentService(verify_repo, doc_type_repo, delivery_repo, request_repo)

        delivery_repo.mark_acknowledged.return_value = None
        with pytest.raises(DocumentDeliveryNotFoundError):
            await svc.acknowledge_delivery(cid, keep_deliv.id)

        delivery_repo.get_for_recipient.return_value = keep_deliv
        with pytest.raises(DocumentDeliveryValidationError):
            await svc.upload_signed_delivery(cid, keep_deliv.id, "https://cdn.example.com/s.pdf")

        delivery_repo.get_for_recipient.return_value = sign_deliv
        delivery_repo.submit_signed.return_value = _make_delivery(
            cid, delivery_type="signature_required", status="signed_uploaded"
        )
        res = await svc.upload_signed_delivery(cid, sign_deliv.id, "https://cdn.example.com/s.pdf")
        assert res.status == "signed_uploaded"

    @pytest.mark.asyncio
    async def test_list_document_requests_delegates_to_repo(self, repos):
        verify_repo, doc_type_repo, delivery_repo, request_repo = repos
        cid = uuid4()
        req = CustomerDocumentRequestDomain(id=uuid4(), customer_id=cid, document_id=uuid4())
        request_repo.list_for_customer.return_value = [req]

        svc = CustomerDocumentService(verify_repo, doc_type_repo, delivery_repo, request_repo)
        out = await svc.list_document_requests(cid, status="pending")
        assert out == [req]
        request_repo.list_for_customer.assert_awaited_once_with(cid, status="pending")
