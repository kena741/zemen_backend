"""Integration tests for customer document endpoints and admin customer document workflows."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.document import AdminDocument
from tests.conftest import _auth_headers


@pytest.mark.asyncio
async def test_customer_documents_auth_and_role_guards(client: AsyncClient, seed_provider):
    # Unauthenticated -> 401
    assert (await client.get("/api/v1/customers/me/documents")).status_code == 401
    assert (await client.get("/api/v1/customers/me/document-deliveries")).status_code == 401
    assert (await client.get("/api/v1/customers/me/document-requests")).status_code == 401

    # Provider-only user -> 403
    _, _, _, prov_tok = await seed_provider()
    ph = _auth_headers(prov_tok)
    assert (await client.get("/api/v1/customers/me/documents", headers=ph)).status_code == 403
    assert (await client.get("/api/v1/customers/me/document-deliveries", headers=ph)).status_code == 403
    assert (await client.get("/api/v1/customers/me/document-requests", headers=ph)).status_code == 403


@pytest.mark.asyncio
async def test_customer_documents_submit_replace_delete_and_isolation(
    client: AsyncClient,
    seed_customer,
    seed_document,
):
    cust1, _, _, tok1 = await seed_customer()
    cust2, _, _, tok2 = await seed_customer()
    h1 = _auth_headers(tok1)
    h2 = _auth_headers(tok2)

    doc_type = await seed_document(name="Passport", active=True)
    inactive_type = await seed_document(name="Old Type", active=False)

    # Inactive document type rejected (422)
    bad_resp = await client.put(
        "/api/v1/customers/me/documents",
        headers=h1,
        json={
            "documents": [
                {"documentId": str(inactive_type.id), "documentImage": "https://cdn.example.com/a.jpg"}
            ]
        },
    )
    assert bad_resp.status_code == 422

    # Invalid URL scheme rejected (422)
    xss_resp = await client.put(
        "/api/v1/customers/me/documents",
        headers=h1,
        json={
            "documents": [
                {"documentId": str(doc_type.id), "documentImage": "javascript:alert(1)"}
            ]
        },
    )
    assert xss_resp.status_code == 422

    # Submit valid document
    sub_resp = await client.put(
        "/api/v1/customers/me/documents",
        headers=h1,
        json={
            "documents": [
                {"documentId": str(doc_type.id), "documentImage": "https://cdn.example.com/passport1.jpg"}
            ],
            "customerName": "Cust One",
        },
    )
    assert sub_resp.status_code == 200
    items = sub_resp.json()
    assert len(items) == 1
    doc_row_id = items[0]["id"]
    assert items[0]["documentName"] == "Passport"
    assert items[0]["isVerify"] is None

    # Replace same document type replaces row
    rep_resp = await client.put(
        "/api/v1/customers/me/documents",
        headers=h1,
        json={
            "documents": [
                {"documentId": str(doc_type.id), "documentImage": "https://cdn.example.com/passport2.jpg"}
            ]
        },
    )
    assert rep_resp.status_code == 200
    assert rep_resp.json()[0]["documentImage"] == "https://cdn.example.com/passport2.jpg"
    replaced_row_id = rep_resp.json()[0]["id"]
    assert replaced_row_id != doc_row_id

    listed = (await client.get("/api/v1/customers/me/documents", headers=h1)).json()
    assert len(listed) == 1

    # Customer 2 cannot see or delete Customer 1's document
    assert (await client.get("/api/v1/customers/me/documents", headers=h2)).json() == []
    assert (
        await client.delete(f"/api/v1/customers/me/documents/{replaced_row_id}", headers=h2)
    ).status_code == 404

    # Customer 1 deletes their document
    del_resp = await client.delete(f"/api/v1/customers/me/documents/{replaced_row_id}", headers=h1)
    assert del_resp.status_code == 204
    assert (await client.get("/api/v1/customers/me/documents", headers=h1)).json() == []


@pytest.mark.asyncio
async def test_customer_and_admin_document_deliveries_requests_and_review_e2e(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_customer,
    seed_admin,
    seed_document,
):
    cust, _, _, cust_tok = await seed_customer()
    other_cust, _, _, other_tok = await seed_customer()
    _, _, _, admin_tok = await seed_admin()

    ch = _auth_headers(cust_tok)
    oh = _auth_headers(other_tok)
    ah = _auth_headers(admin_tok)

    now = datetime.now(timezone.utc)
    admin_doc_keep = AdminDocument(
        id=uuid4(),
        title="Customer Terms",
        category="agreement",
        storage_path="admin_documents/terms.pdf",
        file_name="terms.pdf",
        mime_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    admin_doc_sign = AdminDocument(
        id=uuid4(),
        title="Customer Liability Waiver",
        category="agreement",
        storage_path="admin_documents/waiver.pdf",
        file_name="waiver.pdf",
        mime_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    db_session.add_all([admin_doc_keep, admin_doc_sign])
    await db_session.flush()

    doc_type = await seed_document(name="Kebele ID")

    # 1. Admin sends keep_digital and signature_required deliveries to customer
    d1_resp = await client.post(
        f"/api/v1/admin/customers/{cust.id}/document-deliveries",
        headers=ah,
        json={"documentId": str(admin_doc_keep.id), "deliveryType": "keep_digital", "note": "Keep copy"},
    )
    assert d1_resp.status_code == 200, d1_resp.text
    keep_id = d1_resp.json()["delivery"]["id"]

    d2_resp = await client.post(
        f"/api/v1/admin/customers/{cust.id}/document-deliveries",
        headers=ah,
        json={
            "documentId": str(admin_doc_sign.id),
            "deliveryType": "signature_required",
            "note": "Sign please",
        },
    )
    assert d2_resp.status_code == 200
    sign_id = d2_resp.json()["delivery"]["id"]

    # Admin lists deliveries for customer
    admin_delivs = await client.get(
        f"/api/v1/admin/customers/{cust.id}/document-deliveries", headers=ah
    )
    assert admin_delivs.status_code == 200
    assert len(admin_delivs.json()["deliveries"]) == 2

    # 2. Customer lists, acknowledges keep_digital, and uploads signed for signature_required
    cust_delivs = await client.get("/api/v1/customers/me/document-deliveries", headers=ch)
    assert cust_delivs.status_code == 200
    assert len(cust_delivs.json()) == 2

    # Other customer cannot acknowledge or upload signed for cust's deliveries
    assert (
        await client.post(f"/api/v1/customers/me/document-deliveries/{keep_id}/acknowledge", headers=oh)
    ).status_code == 404

    ack_resp = await client.post(
        f"/api/v1/customers/me/document-deliveries/{keep_id}/acknowledge", headers=ch
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "acknowledged"

    bad_sign = await client.post(
        f"/api/v1/customers/me/document-deliveries/{keep_id}/upload-signed",
        headers=ch,
        json={"signedDocumentUrl": "https://cdn.example.com/signed.pdf"},
    )
    assert bad_sign.status_code == 422

    sign_resp = await client.post(
        f"/api/v1/customers/me/document-deliveries/{sign_id}/upload-signed",
        headers=ch,
        json={"signedDocumentUrl": "https://cdn.example.com/signed_waiver.pdf"},
    )
    assert sign_resp.status_code == 200
    assert sign_resp.json()["status"] == "signed_uploaded"
    assert sign_resp.json()["signedDocumentUrl"] == "https://cdn.example.com/signed_waiver.pdf"

    # 3. Admin creates document submission request -> customer lists & fulfills -> auto-submitted
    req_create = await client.post(
        f"/api/v1/admin/customers/{cust.id}/document-requests",
        headers=ah,
        json={"documentId": str(doc_type.id), "note": "Need front & back"},
    )
    assert req_create.status_code == 200
    assert req_create.json()["request"]["status"] == "pending"

    cust_reqs = await client.get("/api/v1/customers/me/document-requests", headers=ch)
    assert cust_reqs.status_code == 200
    assert len(cust_reqs.json()) == 1
    assert cust_reqs.json()[0]["documentName"] == "Kebele ID"

    sub_resp = await client.put(
        "/api/v1/customers/me/documents",
        headers=ch,
        json={
            "documents": [
                {"documentId": str(doc_type.id), "documentImage": "https://cdn.example.com/kebele.jpg"}
            ]
        },
    )
    assert sub_resp.status_code == 200
    verify_doc_id = sub_resp.json()[0]["id"]

    # Pending requests now empty; submitted has verifyDocumentId linked
    assert (await client.get("/api/v1/customers/me/document-requests", headers=ch)).json() == []
    submitted_reqs = (
        await client.get("/api/v1/customers/me/document-requests?status=submitted", headers=ch)
    ).json()
    assert len(submitted_reqs) == 1
    assert submitted_reqs[0]["verifyDocumentId"] == verify_doc_id

    # Admin lists requests
    admin_reqs = await client.get(
        f"/api/v1/admin/customers/{cust.id}/document-requests", headers=ah
    )
    assert admin_reqs.status_code == 200
    assert admin_reqs.json()["requests"][0]["status"] == "submitted"

    # 4. Admin reviews submitted customer document (list -> reject -> approve)
    admin_docs = await client.get(f"/api/v1/admin/customers/{cust.id}/documents", headers=ah)
    assert admin_docs.status_code == 200
    assert len(admin_docs.json()["data"]) == 1

    rej = await client.post(
        f"/api/v1/admin/customer-verify-documents/{verify_doc_id}/reject",
        headers=ah,
        json={"rejectionReason": "Blurry photo"},
    )
    assert rej.status_code == 200
    assert rej.json()["data"]["isVerify"] is False
    assert rej.json()["data"]["rejectionReason"] == "Blurry photo"

    app_resp = await client.post(
        f"/api/v1/admin/customer-verify-documents/{verify_doc_id}/approve",
        headers=ah,
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["data"]["isVerify"] is True
    assert app_resp.json()["data"]["rejectionReason"] is None
