"""Unit tests for ProviderDocumentService (submissions, deliveries, and requests)."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.provider import ProviderDocumentService
from app.domain.exceptions import (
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


@pytest.fixture
def doc_deps():
    return (
        AsyncMock(),  # verify_repo
        AsyncMock(),  # doc_type_repo
        AsyncMock(),  # provider_repo
        AsyncMock(),  # delivery_repo
        AsyncMock(),  # request_repo
    )


@pytest.fixture
def doc_service(doc_deps):
    return ProviderDocumentService(*doc_deps)


@pytest.mark.asyncio
async def test_submit_documents_validates_type_marks_requests_and_syncs(doc_service, doc_deps):
    verify_repo, doc_type_repo, provider_repo, _, request_repo = doc_deps
    prov_id = uuid4()
    doc_id = uuid4()
    vd_id = uuid4()
    sub_id = uuid4()

    doc_type_repo.get_active_by_id.return_value = SimpleNamespace(id=doc_id, name="License", active=True)
    verify_repo.replace_document_for_provider.return_value = VerifyDocumentDomain(
        id=vd_id, provider_id=prov_id, created_at=datetime.now(timezone.utc),
        document_id=doc_id, document_image="https://cdn/doc.jpg",
    )
    verify_repo.get_approved_subcategory_ids.return_value = [sub_id]

    res = await doc_service.submit_documents(prov_id, [(doc_id, "https://cdn/doc.jpg")])
    assert len(res) == 1
    request_repo.mark_submitted_for_document.assert_awaited_once_with(
        provider_id=prov_id, document_id=doc_id, verify_document_id=vd_id
    )
    provider_repo.update_provider.assert_awaited_once_with(
        prov_id, {"verified_subcategory_ids": [sub_id]}
    )


@pytest.mark.asyncio
async def test_submit_document_invalid_type_raises_validation_error(doc_service, doc_deps):
    _, doc_type_repo, _, _, _ = doc_deps
    doc_type_repo.get_active_by_id.return_value = None

    with pytest.raises(ProviderDocumentValidationError):
        await doc_service.submit_document(uuid4(), uuid4(), "https://cdn/doc.jpg")


@pytest.mark.asyncio
async def test_delete_document_syncs_or_raises_not_found(doc_service, doc_deps):
    verify_repo, _, provider_repo, _, _ = doc_deps
    prov_id = uuid4()
    doc_id = uuid4()

    verify_repo.delete_by_provider_and_doc_id.return_value = True
    verify_repo.get_approved_subcategory_ids.return_value = []
    await doc_service.delete_document(prov_id, doc_id)
    provider_repo.update_provider.assert_awaited_once_with(prov_id, {"verified_subcategory_ids": []})

    verify_repo.delete_by_provider_and_doc_id.return_value = False
    with pytest.raises(ProviderDocumentNotFoundError):
        await doc_service.delete_document(prov_id, doc_id)


@pytest.mark.asyncio
async def test_deliveries_acknowledge_and_upload_signed(doc_service, doc_deps):
    _, _, _, delivery_repo, _ = doc_deps
    prov_id = uuid4()
    deliv_id = uuid4()
    now = datetime.now(timezone.utc)

    delivery_repo.mark_acknowledged.return_value = None
    with pytest.raises(DocumentDeliveryNotFoundError):
        await doc_service.acknowledge_delivery(prov_id, deliv_id)

    delivery_repo.get_for_recipient.return_value = DocumentDeliveryDomain(
        id=deliv_id, document_id=uuid4(), recipient_type="provider", recipient_id=prov_id,
        sent_by=uuid4(), sent_at=now, delivery_type="keep_digital", status="sent",
    )
    with pytest.raises(DocumentDeliveryValidationError):
        await doc_service.upload_signed_delivery(prov_id, deliv_id, "https://cdn/signed.pdf")


@pytest.mark.asyncio
async def test_list_document_requests(doc_service, doc_deps):
    _, _, _, _, request_repo = doc_deps
    prov_id = uuid4()
    request_repo.list_for_provider.return_value = [
        ProviderDocumentRequestDomain(id=uuid4(), provider_id=prov_id, document_id=uuid4())
    ]
    rows = await doc_service.list_document_requests(prov_id, status="pending")
    assert len(rows) == 1
    request_repo.list_for_provider.assert_awaited_once_with(prov_id, status="pending")
