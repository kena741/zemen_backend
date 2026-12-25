"""
Integration tests: /api/v1/providers endpoints.

Covers:
  - Profile: GET /me, PUT /me, DELETE /me
  - Lookups: GET / (providerId or phone)
  - Company: GET /me/company, PUT /me/company
  - Handymen: GET /me/handymen, POST /me/handymen, GET /me/handymen/{id}, PATCH /me/handymen/{id}, DELETE /me/handymen/{id}
  - Documents: GET /me/documents, PUT /me/documents, DELETE /me/documents/{id}
  - Payment Methods: GET /me/payment-methods, PUT /me/payment-methods, DELETE /me/payment-methods/{id}
  - Services: GET /me/services, POST /me/services, GET /me/services/{id}, PATCH /me/services/{id}, DELETE /me/services/{id}
"""

import secrets
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


# ---------------------------------------------------------------------------
# Profile endpoints
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_provider_profile_401(client: AsyncClient):
    resp = await client.get("/api/v1/providers/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_provider_profile_403_for_customer(customer_client):
    client, _ = customer_client
    resp = await client.get("/api/v1/providers/me")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_get_provider_profile_200(provider_client):
    client, prov = provider_client
    resp = await client.get("/api/v1/providers/me")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == str(prov.id)
    assert data["firstName"] == prov.first_name
    assert data["lastName"] == prov.last_name


@pytest.mark.asyncio
async def test_update_provider_profile_200(provider_client):
    client, prov = provider_client
    payload = {
        "firstName": "UpdatedProv",
        "lastName": "UpdatedLast",
        "address": "Bole Subcity, House 456",
    }
    resp = await client.put("/api/v1/providers/me", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["firstName"] == "UpdatedProv"
    assert data["lastName"] == "UpdatedLast"
    assert data["address"] == "Bole Subcity, House 456"


@pytest.mark.asyncio
async def test_update_provider_fcm_token_200(provider_client):
    client, prov = provider_client
    resp = await client.put("/api/v1/providers/me", json={"fcmToken": "prov_token_abc123"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == str(prov.id)


@pytest.mark.asyncio
async def test_archive_provider_profile_200(provider_client):
    client, prov = provider_client
    resp = await client.delete("/api/v1/providers/me")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == str(prov.id)


@pytest.mark.asyncio
async def test_get_provider_by_id_200(client: AsyncClient, seed_provider):
    prov, _, _, _ = await seed_provider()
    resp = await client.get("/api/v1/providers", params={"providerId": str(prov.id)})
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == str(prov.id)


@pytest.mark.asyncio
async def test_get_provider_by_id_404(client: AsyncClient):
    resp = await client.get("/api/v1/providers", params={"providerId": str(uuid4())})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_provider_by_phone_and_missing_params(client: AsyncClient, seed_provider):
    prov, _, _, _ = await seed_provider()
    resp = await client.get("/api/v1/providers", params={"phone": prov.phone_number})
    assert resp.status_code == 200
    assert resp.json()["id"] == str(prov.id)

    missing_resp = await client.get("/api/v1/providers", params={"phone": "+251999999999"})
    assert missing_resp.status_code == 404

    no_params = await client.get("/api/v1/providers")
    assert no_params.status_code == 422


@pytest.mark.asyncio
async def test_update_provider_profile_validation_422(provider_client):
    client, _ = provider_client
    assert (await client.put("/api/v1/providers/me", json={"phoneNumber": "   "})).status_code == 422
    assert (await client.put("/api/v1/providers/me", json={"fcmToken": "   "})).status_code == 422


# ---------------------------------------------------------------------------
# Company details
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_provider_company_empty(provider_client):
    client, _ = provider_client
    resp = await client.get("/api/v1/providers/me/company")
    assert resp.status_code == 200
    assert resp.json() is None


@pytest.mark.asyncio
async def test_upsert_provider_company(provider_client):
    client, prov = provider_client
    payload = {
        "companyName": "Alpha Cleaners PLC",
        "companyEmail": "contact@alphacleaners.com",
        "companyPhone": "+251911223344",
        "businessRegistrationNumber": "BR-987654",
    }
    resp = await client.put("/api/v1/providers/me/company", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["companyName"] == "Alpha Cleaners PLC"
    assert data["providerId"] == str(prov.id)

    # Verify retrieval
    get_resp = await client.get("/api/v1/providers/me/company")
    assert get_resp.status_code == 200
    assert get_resp.json()["companyName"] == "Alpha Cleaners PLC"


@pytest.mark.asyncio
async def test_provider_company_full_crud(provider_client):
    client, _ = provider_client

    # Missing name -> 422
    bad_resp = await client.post("/api/v1/providers/me/company", json={"industry": "Cleaning"})
    assert bad_resp.status_code == 422

    # Create -> 201
    create_resp = await client.post(
        "/api/v1/providers/me/company",
        json={"name": "Beta Services", "website": ""},
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["name"] == "Beta Services"
    assert create_resp.json()["website"] is None

    # Duplicate create -> 409
    dup_resp = await client.post("/api/v1/providers/me/company", json={"name": "Dup"})
    assert dup_resp.status_code == 409

    # Delete -> 204, second delete -> 404
    del_resp = await client.delete("/api/v1/providers/me/company")
    assert del_resp.status_code == 204
    assert (await client.delete("/api/v1/providers/me/company")).status_code == 404


# ---------------------------------------------------------------------------
# Handymen personnel
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_handyman_crud(provider_client):
    client, prov = provider_client

    # 1. List initially empty
    resp = await client.get("/api/v1/providers/me/handymen")
    assert resp.status_code == 200
    assert resp.json() == []

    # 2. Create handyman
    random_phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    create_payload = {
        "firstName": "John",
        "lastName": "Plumber",
        "phoneNumber": random_phone,
        "email": f"john_{secrets.token_hex(4)}@example.com",
        "handymanType": "staff",
    }
    create_resp = await client.post("/api/v1/providers/me/handymen", json=create_payload)
    assert create_resp.status_code == 201
    hm_data = create_resp.json()
    hm_id = hm_data["id"]
    assert hm_data["firstName"] == "John"
    assert hm_data["providerId"] == str(prov.id)

    # 3. Get single handyman
    get_resp = await client.get(f"/api/v1/providers/me/handymen/{hm_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == hm_id

    # 4. Patch handyman
    patch_resp = await client.patch(
        f"/api/v1/providers/me/handymen/{hm_id}",
        json={"firstName": "Johnny"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["firstName"] == "Johnny"

    # 5. Delete handyman
    del_resp = await client.delete(f"/api/v1/providers/me/handymen/{hm_id}")
    assert del_resp.status_code == 204

    # 6. Verify deleted
    get_del = await client.get(f"/api/v1/providers/me/handymen/{hm_id}")
    assert get_del.status_code == 404


@pytest.mark.asyncio
async def test_handyman_validation_conflicts_and_isolation(
    provider_client,
    seed_provider,
    seed_booking,
    db_session,
):
    from app.api.v1.routers.provider.deps import get_provider_handymen_service

    client, prov = provider_client
    other_prov, _, _, _ = await seed_provider()

    phone_local = f"09{secrets.randbelow(90000000) + 10000000}"
    create_resp = await client.post(
        "/api/v1/providers/me/handymen",
        json={"firstName": "Dawit", "phoneNumber": phone_local, "isActive": True},
    )
    assert create_resp.status_code == 201
    hm = create_resp.json()
    assert hm["phoneNumber"] == f"+251{phone_local[1:]}"
    assert hm["isActive"] is True

    # Duplicate phone for same provider -> 409
    dup_resp = await client.post(
        "/api/v1/providers/me/handymen",
        json={"firstName": "Dup", "phoneNumber": hm["phoneNumber"]},
    )
    assert dup_resp.status_code == 409

    # Empty patch -> 422
    empty_patch = await client.patch(f"/api/v1/providers/me/handymen/{hm['id']}", json={})
    assert empty_patch.status_code == 422

    # Active filter
    deact_resp = await client.patch(
        f"/api/v1/providers/me/handymen/{hm['id']}",
        json={"isActive": False},
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["isActive"] is False
    assert deact_resp.json()["active"] is False

    active_list = (await client.get("/api/v1/providers/me/handymen", params={"active": True})).json()
    assert hm["id"] not in [row["id"] for row in active_list]
    inactive_list = (await client.get("/api/v1/providers/me/handymen", params={"active": False})).json()
    assert hm["id"] in [row["id"] for row in inactive_list]

    # Deleting a handyman assigned to a booking -> 409
    bk = await seed_booking(provider_id=prov.id)
    bk.handyman_id = hm["id"]
    await db_session.flush()
    del_assigned = await client.delete(f"/api/v1/providers/me/handymen/{hm['id']}")
    assert del_assigned.status_code == 409

    # Cross-provider isolation via service layer (another provider cannot access)
    from uuid import UUID
    from app.domain.exceptions import HandymanNotFoundError

    svc = get_provider_handymen_service(db_session)
    with pytest.raises(HandymanNotFoundError):
        await svc.get_handyman(other_prov.id, UUID(hm["id"]))


# ---------------------------------------------------------------------------
# Verification Documents
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_provider_documents_empty(provider_client):
    client, _ = provider_client
    resp = await client.get("/api/v1/providers/me/documents")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_submit_and_delete_documents(provider_client, seed_document):
    client, _ = provider_client
    doc = await seed_document()
    doc_id = doc.id
    payload = {
        "providerName": "Test Provider",
        "providerEmail": "provider@test.com",
        "documents": [
            {
                "documentId": str(doc_id),
                "documentImage": "https://example.com/license.jpg",
            }
        ],
    }
    resp = await client.put("/api/v1/providers/me/documents", json=payload)
    assert resp.status_code == 200
    docs = resp.json()
    assert len(docs) == 1
    assert docs[0]["documentImage"] == "https://example.com/license.jpg"

    # Delete document
    del_resp = await client.delete(f"/api/v1/providers/me/documents/{doc_id}")
    assert del_resp.status_code == 204
    assert (await client.delete(f"/api/v1/providers/me/documents/{doc_id}")).status_code == 404


@pytest.mark.asyncio
async def test_submit_invalid_document_type_422(provider_client):
    client, _ = provider_client
    resp = await client.put(
        "/api/v1/providers/me/documents",
        json={"documents": [{"documentId": str(uuid4()), "documentImage": "https://example.com/a.jpg"}]},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_provider_document_deliveries_and_requests_real_db(
    provider_client, db_session, seed_document
):
    from datetime import datetime, timezone
    from app.persistence.sqlalchemy.models.document import (
        AdminDocument,
        DocumentDelivery,
        ProviderDocumentRequest,
    )

    client, prov = provider_client
    now = datetime.now(timezone.utc)

    # Seed AdminDocuments & DocumentDeliveries (keep_digital + signature_required)
    admin_doc_keep = AdminDocument(
        id=uuid4(),
        title="Tax Guide",
        category="guide",
        storage_path="admin/tax_guide.pdf",
        file_name="tax_guide.pdf",
        mime_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    admin_doc_sign = AdminDocument(
        id=uuid4(),
        title="Service Agreement",
        category="agreement",
        storage_path="admin/agreement.pdf",
        file_name="agreement.pdf",
        mime_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    keep_delivery = DocumentDelivery(
        id=uuid4(),
        document_id=admin_doc_keep.id,
        recipient_type="provider",
        recipient_id=prov.id,
        delivery_type="keep_digital",
        status="sent",
        note="Keep for your records",
        sent_at=now,
    )
    sign_delivery = DocumentDelivery(
        id=uuid4(),
        document_id=admin_doc_sign.id,
        recipient_type="provider",
        recipient_id=prov.id,
        delivery_type="signature_required",
        status="sent",
        note="Please sign and upload",
        sent_at=now,
    )
    doc_type = await seed_document(name="Renewed Trade License")
    doc_req = ProviderDocumentRequest(
        id=uuid4(),
        provider_id=prov.id,
        document_id=doc_type.id,
        note="Please upload renewed license",
        status="pending",
        created_at=now,
        updated_at=now,
    )
    db_session.add_all([admin_doc_keep, admin_doc_sign, keep_delivery, sign_delivery, doc_req])
    await db_session.flush()

    # 1. List deliveries
    deliv_resp = await client.get("/api/v1/providers/me/document-deliveries")
    assert deliv_resp.status_code == 200
    assert len(deliv_resp.json()) == 2

    # 2. Acknowledge keep_digital & reject upload-signed on keep_digital
    ack_resp = await client.post(
        f"/api/v1/providers/me/document-deliveries/{keep_delivery.id}/acknowledge"
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "acknowledged"

    bad_sign = await client.post(
        f"/api/v1/providers/me/document-deliveries/{keep_delivery.id}/upload-signed",
        json={"signedDocumentUrl": "https://cdn.example.com/signed.pdf"},
    )
    assert bad_sign.status_code == 422

    # 3. Upload signed for signature_required
    sign_resp = await client.post(
        f"/api/v1/providers/me/document-deliveries/{sign_delivery.id}/upload-signed",
        json={"signedDocumentUrl": "https://cdn.example.com/signed_agreement.pdf"},
    )
    assert sign_resp.status_code == 200
    assert sign_resp.json()["status"] == "signed_uploaded"
    assert sign_resp.json()["signedDocumentUrl"] == "https://cdn.example.com/signed_agreement.pdf"

    # 4. Document submission request -> upload -> auto-transitions to submitted
    req_resp = await client.get("/api/v1/providers/me/document-requests")
    assert req_resp.status_code == 200
    assert len(req_resp.json()) == 1
    assert req_resp.json()[0]["documentName"] == "Renewed Trade License"

    submit_resp = await client.put(
        "/api/v1/providers/me/documents",
        json={
            "documents": [
                {"documentId": str(doc_type.id), "documentImage": "https://cdn.example.com/license.jpg"}
            ]
        },
    )
    assert submit_resp.status_code == 200

    assert (await client.get("/api/v1/providers/me/document-requests")).json() == []
    submitted_reqs = (
        await client.get("/api/v1/providers/me/document-requests", params={"status": "submitted"})
    ).json()
    assert len(submitted_reqs) == 1
    assert submitted_reqs[0]["verifyDocumentId"] == submit_resp.json()[0]["id"]


# ---------------------------------------------------------------------------
# Payment Methods
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_provider_payment_methods_crud(provider_client):
    client, prov = provider_client

    # 1. List initially empty
    resp = await client.get("/api/v1/providers/me/payment-methods")
    assert resp.status_code == 200
    assert resp.json() == []

    # 2. Upsert bank payment method
    payload = {
        "methodType": "bank",
        "holderName": "Test Provider LLC",
        "bankName": "Commercial Bank of Ethiopia",
        "accountNumber": "1000123456789",
    }
    create_resp = await client.put("/api/v1/providers/me/payment-methods", json=payload)
    assert create_resp.status_code == 200
    pm_data = create_resp.json()
    assert pm_data["holderName"] == "Test Provider LLC"
    assert pm_data["providerId"] == str(prov.id)
    assert pm_data["isDefault"] is True
    pm_id = pm_data["id"]

    # 3. Get single payment method
    get_resp = await client.get(f"/api/v1/providers/me/payment-methods/{pm_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == pm_id

    # 4. Partial PATCH (no accountNumber required) + soft deactivate via isActive=false
    patch_resp = await client.patch(
        f"/api/v1/providers/me/payment-methods/{pm_id}",
        json={"holderName": "Updated Holder LLC", "isActive": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["holderName"] == "Updated Holder LLC"
    assert patch_resp.json()["isActive"] is False
    assert patch_resp.json()["isDefault"] is False

    # 5. Filter list by isActive
    active_rows = (
        await client.get("/api/v1/providers/me/payment-methods", params={"isActive": True})
    ).json()
    assert pm_id not in [r["id"] for r in active_rows]
    inactive_rows = (
        await client.get("/api/v1/providers/me/payment-methods", params={"isActive": False})
    ).json()
    assert pm_id in [r["id"] for r in inactive_rows]

    # 6. Empty patch -> 422
    assert (
        await client.patch(f"/api/v1/providers/me/payment-methods/{pm_id}", json={})
    ).status_code == 422

    # 7. Hard delete payment method -> 204, subsequent GET -> 404
    del_resp = await client.delete(f"/api/v1/providers/me/payment-methods/{pm_id}")
    assert del_resp.status_code == 204
    assert (
        await client.get(f"/api/v1/providers/me/payment-methods/{pm_id}")
    ).status_code == 404


# ---------------------------------------------------------------------------
# Provider Services Management
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_provider_services_crud(provider_client, seed_category, seed_subcategory):
    client, prov = provider_client
    cat = await seed_category(name="Carpentry")
    subcat = await seed_subcategory(category_id=cat.id, name="Furniture Repair")

    # 1. List initially empty
    resp = await client.get("/api/v1/providers/me/services")
    assert resp.status_code == 200
    assert resp.json() == []

    # 2. Create service
    payload = {
        "serviceName": "Chair Fixing",
        "description": "Fix broken wooden chairs",
        "categoryId": str(cat.id),
        "subCategoryId": str(subcat.id),
        "type": "fixed",
        "serviceLocationMode": "onsite",
        "price": 250.0,
        "serviceImage": ["https://example.com/chair.jpg"],
    }
    create_resp = await client.post("/api/v1/providers/me/services", json=payload)
    assert create_resp.status_code == 201
    svc_data = create_resp.json()
    svc_id = svc_data["id"]
    assert svc_data["serviceName"] == "Chair Fixing"

    # 3. Get single service
    get_resp = await client.get(f"/api/v1/providers/me/services/{svc_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == svc_id

    # 4. Patch service
    patch_resp = await client.patch(
        f"/api/v1/providers/me/services/{svc_id}",
        json={"price": 300.0, "description": "Upgraded fixing service"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["price"] == 300.0

    # 5. Delete service
    del_resp = await client.delete(f"/api/v1/providers/me/services/{svc_id}")
    assert del_resp.status_code == 204

    # 6. Verify service is archived (no longer returned in active list)
    active_services = (await client.get("/api/v1/providers/me/services")).json()
    assert svc_id not in [s["id"] for s in active_services]


@pytest.mark.asyncio
async def test_archive_provider_marks_services_inactive_and_hides_from_customers(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_provider,
    seed_service,
    seed_admin,
):
    from app.persistence.sqlalchemy.models.catalog import Service

    # 1. Self-archive via DELETE /api/v1/providers/me
    prov1, _, _, token1 = await seed_provider(activation_paid=True)
    svc1 = await seed_service(provider_id=prov1.id, service_name="Self Archive Svc", approved=True)

    list_before = await client.get("/api/v1/catalog/services")
    assert str(svc1.id) in [s["id"] for s in list_before.json()["items"]]

    arch_self = await client.delete(
        "/api/v1/providers/me",
        headers={"Authorization": f"Bearer {token1}"},
    )
    assert arch_self.status_code == 200, arch_self.text

    await db_session.refresh(svc1)
    assert svc1.status is False
    assert svc1.active is False

    list_after_self = await client.get("/api/v1/catalog/services")
    assert str(svc1.id) not in [s["id"] for s in list_after_self.json()["items"]]
    detail_after_self = await client.get(f"/api/v1/catalog/services/{svc1.id}")
    assert detail_after_self.status_code == 404

    # 2. Admin-archive via PATCH /api/v1/admin/providers/{id}
    _, _, _, admin_token = await seed_admin()
    prov2, _, _, _ = await seed_provider(activation_paid=True)
    svc2 = await seed_service(provider_id=prov2.id, service_name="Admin Archive Svc", approved=True)

    arch_admin = await client.patch(
        f"/api/v1/admin/providers/{prov2.id}",
        json={"action": "archive"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert arch_admin.status_code == 200, arch_admin.text

    await db_session.refresh(svc2)
    assert svc2.status is False
    assert svc2.active is False

    list_after_admin = await client.get("/api/v1/catalog/services")
    assert str(svc2.id) not in [s["id"] for s in list_after_admin.json()["items"]]
    detail_after_admin = await client.get(f"/api/v1/catalog/services/{svc2.id}")
    assert detail_after_admin.status_code == 404

