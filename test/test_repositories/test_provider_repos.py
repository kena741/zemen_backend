"""Unit and mapping tests for Provider and Verification repositories."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.domain.provider import BankMethodDomain, CompanyDomain, ProviderDomain
from app.domain.verification import (
    DocumentDeliveryDomain,
    ProviderDocumentRequestDomain,
    VerifyDocumentDomain,
)
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.provider_bank_repo import ProviderBankRepository
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
from app.persistence.repositories.provider_document_request_repo import (
    ProviderDocumentRequestRepository,
)
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.verify_document_repo import VerifyDocumentRepository
from app.persistence.sqlalchemy.models.document import (
    AdminDocument,
    DocumentDelivery,
    ProviderDocumentRequest,
    VerifyDocument,
)
from app.persistence.sqlalchemy.models.finance import ProviderPaymentMethod
from app.persistence.sqlalchemy.models.identity import Company, Provider
from .conftest import RepoMockSession


@pytest.mark.asyncio
async def test_provider_repo_to_domain():
    prov_id = uuid4()
    user_id = uuid4()
    now = datetime.now(timezone.utc)
    entity = Provider(
        id=prov_id,
        user_id=user_id,
        first_name="Abebe",
        last_name="Bikila",
        email="abebe@example.com",
        phone_number="+251911223344",
        active=True,
        wallet_amount="1500.00",
        activation_paid=True,
        service_tier_max=3,
        verified_subcategory_ids=[],
        created_at=now,
        updated_at=now,
    )

    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = ProviderRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(entity)
    assert domain.id == prov_id
    assert domain.full_name == "Abebe Bikila"
    assert domain.wallet_amount == "1500.00"
    assert domain.activation_paid is True
    assert domain.service_tier_max == 3


@pytest.mark.asyncio
async def test_bank_repo_mapping():
    method_id = uuid4()
    prov_id = uuid4()
    now = datetime.now(timezone.utc)
    entity = ProviderPaymentMethod(
        id=method_id,
        provider_id=prov_id,
        method_type="bank",
        method_code="cbe",
        method_name="Commercial Bank of Ethiopia",
        holder_name="Abebe Bikila",
        account_number="1000123456789",
        is_default=True,
        is_active=True,
        currency="ETB",
        metadata_={},
        created_at=now,
        updated_at=now,
    )

    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = ProviderBankRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(entity)
    assert domain.id == method_id
    assert domain.provider_id == prov_id
    assert domain.account_number == "1000123456789"
    assert domain.is_default is True


@pytest.mark.asyncio
async def test_company_repo_mapping():
    comp_id = uuid4()
    prov_id = uuid4()
    now = datetime.now(timezone.utc)
    entity = Company(
        id=comp_id,
        provider_id=prov_id,
        name="Abebe Tech Solutions",
        company_name="Abebe Tech",
        industry="Home Maintenance",
        created_at=now,
        updated_at=now,
    )

    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = ProviderCompanyRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(entity)
    assert domain.id == comp_id
    assert domain.provider_id == prov_id
    assert domain.industry == "Home Maintenance"


@pytest.mark.asyncio
async def test_verify_document_repo_mapping():
    doc_id = uuid4()
    prov_id = uuid4()
    now = datetime.now(timezone.utc)
    entity = VerifyDocument(
        id=doc_id,
        provider_id=prov_id,
        provider_name="Abebe Bikila",
        document_image="https://storage.googleapis.com/docs/trade_license.jpg",
        is_verify=None,
        created_at=now,
    )

    session = RepoMockSession(scalar_one_or_none_value=entity)
    repo = VerifyDocumentRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(entity, document_name="Trade License", sub_category_name="Plumbing")
    assert domain.id == doc_id
    assert domain.provider_id == prov_id
    assert domain.document_name == "Trade License"
    assert domain.sub_category_name == "Plumbing"
    assert domain.is_verify is None


@pytest.mark.asyncio
async def test_provider_company_repo_create_and_delete():
    prov_id = uuid4()
    session = RepoMockSession()
    repo = ProviderCompanyRepository(session)  # type: ignore[arg-type]

    created = await repo.create_company(prov_id, {"company_name": "Alpha PLC", "industry": "Tech"})
    assert created.provider_id == prov_id
    assert created.name == "Alpha PLC"
    assert created.industry == "Tech"
    assert len(session.added_items) == 1

    deleted = await repo.delete_by_provider_id(prov_id)
    assert deleted is True


@pytest.mark.asyncio
async def test_document_delivery_repo_acknowledge_and_signed():
    delivery_id = uuid4()
    doc_id = uuid4()
    prov_id = uuid4()
    now = datetime.now(timezone.utc)
    entity = DocumentDelivery(
        id=delivery_id,
        document_id=doc_id,
        recipient_type="provider",
        recipient_id=prov_id,
        delivery_type="signature_required",
        status="sent",
        sent_by=uuid4(),
        sent_at=now,
    )
    admin_doc = AdminDocument(
        id=doc_id,
        title="Provider Agreement",
        category="agreement",
        storage_path="admin/agreement.pdf",
        file_name="agreement.pdf",
        mime_type="application/pdf",
        created_at=now,
        updated_at=now,
    )

    class _SeqSession(RepoMockSession):
        def __init__(self, seq):
            super().__init__()
            self._seq = list(seq)

        async def execute(self, stmt):
            self.executed_statements.append(stmt)
            self._current_scalar = self._seq.pop(0) if self._seq else None
            return self

    session = _SeqSession([entity, admin_doc, entity, admin_doc])
    repo = DocumentDeliveryRepository(session)  # type: ignore[arg-type]

    acked = await repo.mark_acknowledged(delivery_id, "provider", prov_id)
    assert acked is not None
    assert acked.status == "acknowledged"
    assert acked.acknowledged_at is not None
    assert acked.document_title == "Provider Agreement"

    signed = await repo.submit_signed(delivery_id, "provider", prov_id, "https://cdn.example.com/signed.pdf")
    assert signed is not None
    assert signed.status == "signed_uploaded"
    assert signed.signed_document_url == "https://cdn.example.com/signed.pdf"
    assert signed.responded_at is not None


@pytest.mark.asyncio
async def test_provider_document_request_repo_create_and_mark_submitted():
    prov_id = uuid4()
    doc_id = uuid4()
    vd_id = uuid4()
    session = RepoMockSession()
    repo = ProviderDocumentRequestRepository(session)  # type: ignore[arg-type]

    req = await repo.create_request(prov_id, doc_id, requested_by=uuid4(), note="Upload TIN")
    assert isinstance(req, ProviderDocumentRequestDomain)
    assert req.provider_id == prov_id
    assert req.document_id == doc_id
    assert req.status == "pending"
    assert req.note == "Upload TIN"

    updated_count = await repo.mark_submitted_for_document(prov_id, doc_id, vd_id)
    assert updated_count == 1

