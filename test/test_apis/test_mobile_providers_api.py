"""API tests for Mobile Provider Profile, Company, Documents, and Handymen endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, SQLAlchemyError

from app.api.v1.routers.provider.deps import (
    get_provider_company_service,
    get_provider_document_service,
    get_provider_profile_service,
)
from app.api.v1.routers.providers import get_handyman_service
from app.core.security.deps import AuthContext
from app.domain.exceptions import (
    CompanyAlreadyExistsError,
    CompanyNotFoundError,
    CompanyValidationError,
    DocumentDeliveryNotFoundError,
    DocumentDeliveryValidationError,
    ProviderDocumentNotFoundError,
    ProviderDocumentValidationError,
    ProviderNotFoundError,
    ValidationError,
)
from app.domain.provider import CompanyDomain, HandymanDomain, ProviderDomain
from app.domain.verification import (
    DocumentDeliveryDomain,
    ProviderDocumentRequestDomain,
    VerifyDocumentDomain,
)


def _provider_ctx() -> tuple[AuthContext, object, object]:
    user_id = uuid4()
    prov_id = uuid4()
    ctx = AuthContext(
        user_id=user_id,
        email="bereket@example.com",
        roles=["provider"],
        provider_id=prov_id,
    )
    return ctx, user_id, prov_id


@pytest.fixture
def mock_profile_service():
    return AsyncMock()


@pytest.fixture
def mock_company_service():
    return AsyncMock()


@pytest.fixture
def mock_doc_service():
    return AsyncMock()


@pytest.fixture
def mock_handyman_service():
    return AsyncMock()


# ======================== Provider Profile ========================


def test_provider_profile_crud_and_lookup(api_client, mock_profile_service):
    ctx, user_id, prov_id = _provider_ctx()
    prov = ProviderDomain(
        id=prov_id,
        user_id=user_id,
        first_name="Bereket",
        last_name="Solomon",
        phone_number="+251911555555",
        active=True,
    )
    mock_profile_service.get_profile.return_value = prov
    mock_profile_service.update_profile.return_value = ProviderDomain(
        id=prov_id,
        user_id=user_id,
        first_name="Updated",
        phone_number="+251911555555",
        active=True,
    )
    mock_profile_service.lookup_profile.return_value = prov
    mock_profile_service.archive_profile.return_value = prov

    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_provider_profile_service] = lambda: mock_profile_service

    # GET /me
    res = client.get("/api/v1/providers/me")
    assert res.status_code == 200
    assert res.json()["firstName"] == "Bereket"

    # PUT /me
    res = client.put("/api/v1/providers/me", json={"firstName": "Updated", "fcmToken": "tok_1"})
    assert res.status_code == 200
    assert res.json()["firstName"] == "Updated"

    # PUT /me validation (blank phone / fcmToken)
    assert client.put("/api/v1/providers/me", json={"phoneNumber": "  "}).status_code == 422
    assert client.put("/api/v1/providers/me", json={"fcmToken": "  "}).status_code == 422

    # GET / (lookup by providerId & phone)
    res = client.get(f"/api/v1/providers?providerId={prov_id}")
    assert res.status_code == 200
    assert res.json()["id"] == str(prov_id)

    mock_profile_service.lookup_profile.side_effect = ValidationError("Provide either 'providerId' or 'phone'.")
    assert client.get("/api/v1/providers").status_code == 422

    mock_profile_service.lookup_profile.side_effect = ProviderNotFoundError(prov_id)
    assert client.get(f"/api/v1/providers?providerId={prov_id}").status_code == 404

    # DELETE /me
    res = client.delete("/api/v1/providers/me")
    assert res.status_code == 200


# ======================== Provider Company ========================


def test_provider_company_crud(api_client, mock_company_service):
    ctx, _, prov_id = _provider_ctx()
    comp = CompanyDomain(
        id=uuid4(),
        provider_id=prov_id,
        name="Bereket Plumbing",
        website="https://bereketplumbing.com",
    )
    mock_company_service.get_company.return_value = None
    mock_company_service.create_company.return_value = comp
    mock_company_service.update_company.return_value = comp

    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_provider_company_service] = lambda: mock_company_service

    # GET /me/company (empty)
    res = client.get("/api/v1/providers/me/company")
    assert res.status_code == 200 and res.json() is None

    # POST /me/company (create)
    res = client.post("/api/v1/providers/me/company", json={"name": "Bereket Plumbing", "website": ""})
    assert res.status_code == 201
    assert res.json()["name"] == "Bereket Plumbing"

    # POST /me/company (conflict & validation)
    mock_company_service.create_company.side_effect = CompanyAlreadyExistsError(prov_id)
    assert client.post("/api/v1/providers/me/company", json={"name": "Dup"}).status_code == 409

    mock_company_service.create_company.side_effect = CompanyValidationError("Company name is required.")
    assert client.post("/api/v1/providers/me/company", json={}).status_code == 422

    # PUT /me/company
    res = client.put("/api/v1/providers/me/company", json={"industry": "Plumbing"})
    assert res.status_code == 200

    # DELETE /me/company
    assert client.delete("/api/v1/providers/me/company").status_code == 204
    mock_company_service.delete_company.side_effect = CompanyNotFoundError(prov_id)
    assert client.delete("/api/v1/providers/me/company").status_code == 404


# ======================== Provider Documents, Deliveries & Requests ========================


def test_provider_documents_deliveries_and_requests(api_client, mock_doc_service):
    ctx, user_id, prov_id = _provider_ctx()
    doc_id = uuid4()
    deliv_id = uuid4()
    req_id = uuid4()
    now = datetime.now(timezone.utc)

    vd = VerifyDocumentDomain(
        id=uuid4(),
        provider_id=prov_id,
        document_id=doc_id,
        document_image="https://bucket/img.png",
        created_at=now,
        is_verify=None,
    )
    delivery = DocumentDeliveryDomain(
        id=deliv_id,
        document_id=uuid4(),
        recipient_type="provider",
        recipient_id=prov_id,
        sent_by=user_id,
        sent_at=now,
        delivery_type="signature_required",
        status="sent",
        document_title="Agreement",
        storage_path="admin/agreement.pdf",
    )
    req = ProviderDocumentRequestDomain(
        id=req_id,
        provider_id=prov_id,
        document_id=doc_id,
        note="Upload trade license",
        status="pending",
        created_at=now,
        updated_at=now,
        document_name="Trade License",
    )

    mock_doc_service.list_provider_documents.return_value = [vd]
    mock_doc_service.submit_documents.return_value = [vd]
    mock_doc_service.list_deliveries.return_value = [delivery]
    mock_doc_service.acknowledge_delivery.return_value = delivery
    mock_doc_service.upload_signed_delivery.return_value = delivery
    mock_doc_service.list_document_requests.return_value = [req]

    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_provider_document_service] = lambda: mock_doc_service

    # Verify documents
    res = client.get("/api/v1/providers/me/documents")
    assert res.status_code == 200 and res.json()[0]["documentId"] == str(doc_id)

    assert client.put(
        "/api/v1/providers/me/documents",
        json={"documents": [{"documentId": str(doc_id), "documentImage": "  "}]},
    ).status_code == 422

    res = client.put(
        "/api/v1/providers/me/documents",
        json={"documents": [{"documentId": str(doc_id), "documentImage": "https://bucket/img.png"}]},
    )
    assert res.status_code == 200

    mock_doc_service.submit_documents.side_effect = ProviderDocumentValidationError("Inactive doc type")
    assert client.put(
        "/api/v1/providers/me/documents",
        json={"documents": [{"documentId": str(doc_id), "documentImage": "https://bucket/img.png"}]},
    ).status_code == 422

    assert client.delete(f"/api/v1/providers/me/documents/{doc_id}").status_code == 204
    mock_doc_service.delete_document.side_effect = ProviderDocumentNotFoundError(doc_id)
    assert client.delete(f"/api/v1/providers/me/documents/{doc_id}").status_code == 404

    # Deliveries
    res = client.get("/api/v1/providers/me/document-deliveries")
    assert res.status_code == 200 and res.json()[0]["documentTitle"] == "Agreement"

    assert client.post(f"/api/v1/providers/me/document-deliveries/{deliv_id}/acknowledge").status_code == 200
    assert client.post(
        f"/api/v1/providers/me/document-deliveries/{deliv_id}/upload-signed",
        json={"signedDocumentUrl": "https://cdn/signed.pdf"},
    ).status_code == 200

    mock_doc_service.acknowledge_delivery.side_effect = DocumentDeliveryNotFoundError(deliv_id)
    assert client.post(f"/api/v1/providers/me/document-deliveries/{deliv_id}/acknowledge").status_code == 404

    mock_doc_service.upload_signed_delivery.side_effect = DocumentDeliveryValidationError("Not required")
    assert client.post(
        f"/api/v1/providers/me/document-deliveries/{deliv_id}/upload-signed",
        json={"signedDocumentUrl": "https://cdn/signed.pdf"},
    ).status_code == 422

    # Requests
    res = client.get("/api/v1/providers/me/document-requests")
    assert res.status_code == 200 and res.json()[0]["status"] == "pending"


# ======================== Handymen ========================


def test_handymen_crud(api_client, mock_handyman_service):
    ctx, _, prov_id = _provider_ctx()
    item = HandymanDomain(
        id=uuid4(),
        provider_id=prov_id,
        first_name="Kassahun",
        last_name="Lemma",
        phone_number="+251911888888",
    )
    mock_handyman_service.list_for_provider.return_value = [item]
    mock_handyman_service.create_handyman.return_value = item

    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_handyman_service] = lambda: mock_handyman_service

    res = client.get("/api/v1/providers/me/handymen")
    assert res.status_code == 200 and len(res.json()) == 1

    res2 = client.post(
        "/api/v1/providers/me/handymen",
        json={"firstName": "Kassahun", "lastName": "Lemma", "phoneNumber": "+251911888888"},
    )
    assert res2.status_code == 201 and res2.json()["firstName"] == "Kassahun"


# ======================== Database Error Sanitization ========================


@pytest.mark.parametrize(
    ("exc", "expected_status", "expected_msg"),
    [
        (
            IntegrityError(
                "INSERT INTO companies ...",
                {},
                Exception('duplicate key value violates unique constraint "companies_provider_id_key"'),
            ),
            409,
            "Database integrity constraint violated.",
        ),
        (
            DataError("UPDATE provider ...", {}, Exception("invalid input syntax for type uuid")),
            400,
            "Invalid data format.",
        ),
        (
            OperationalError("SELECT 1", {}, Exception("connection to server at 10.0.0.5 refused")),
            503,
            "Database service temporarily unavailable.",
        ),
        (
            SQLAlchemyError("raw internal sqlalchemy trace"),
            500,
            "An unexpected database error occurred.",
        ),
    ],
)
def test_database_errors_do_not_leak_to_client(
    api_client, mock_profile_service, exc, expected_status, expected_msg
):
    ctx, _, _ = _provider_ctx()
    mock_profile_service.get_profile.side_effect = exc

    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_provider_profile_service] = lambda: mock_profile_service

    res = client.get("/api/v1/providers/me")
    assert res.status_code == expected_status
    body = res.json()
    assert body["message"] == expected_msg
    assert body["details"] == {}
    raw_text = res.text.lower()
    assert "select" not in raw_text
    assert "insert" not in raw_text
    assert "companies_provider_id_key" not in raw_text
    assert "10.0.0.5" not in raw_text
