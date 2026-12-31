"""Modular end-to-end integration test across Customer, Provider, and Admin.

Flow covered:
1. Customer and Provider register new accounts via /api/v1/auth/signup/*.
2. Admin creates a Category and SubCategory and verifies public catalog visibility.
3. Provider attempts service creation before activation -> blocked (422); Admin activates
   provider; Provider creates a Service under the new Category/SubCategory; Admin approves it.
4. Customer creates a booking for that Service (minimal tamper-proof payload -> pending).
5. Provider receives the pending booking and accepts it (-> accepted); Customer sees update.
6. Admin monitors booking creation, status transition, operational counts, directory reads,
   and audit trail (/api/v1/admin/activity-logs).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from httpx import AsyncClient


@dataclass(frozen=True)
class ActorSession:
    """Authenticated actor context with HTTP Authorization header."""

    actor_id: UUID
    user_id: UUID
    headers: dict[str, str]


@dataclass(frozen=True)
class CatalogSeed:
    """Category and subcategory created by Admin for the test workflow."""

    category_id: UUID
    subcategory_id: UUID
    category_name: str
    subcategory_name: str


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _create_customer_actor(client: AsyncClient) -> ActorSession:
    suffix = secrets.token_hex(4)
    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    email = f"e2e_cust_{suffix}@example.com"

    resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "password": "CustomerPass123!",
            "first_name": "E2E",
            "last_name": "Customer",
            "phone": phone,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    token = body.get("accessToken") or body["access_token"]
    headers = _bearer(token)
    cust_id = UUID(body.get("customerId") or body["customer_id"])

    me_resp = await client.get("/api/v1/customers/me", headers=headers)
    assert me_resp.status_code == 200, me_resp.text
    assert me_resp.json()["id"] == str(cust_id)

    return ActorSession(actor_id=cust_id, user_id=UUID(body["user"]["id"]), headers=headers)


async def _create_provider_actor(client: AsyncClient) -> ActorSession:
    suffix = secrets.token_hex(4)
    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    email = f"e2e_prov_{suffix}@example.com"

    resp = await client.post(
        "/api/v1/auth/signup/provider",
        json={
            "email": email,
            "password": "ProviderPass123!",
            "first_name": "E2E",
            "last_name": "Provider",
            "phone": phone,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    token = body.get("accessToken") or body["access_token"]
    headers = _bearer(token)
    prov_id = UUID(body.get("providerId") or body["provider_id"])

    me_resp = await client.get("/api/v1/providers/me", headers=headers)
    assert me_resp.status_code == 200, me_resp.text
    me_data = me_resp.json()
    assert me_data["id"] == str(prov_id)
    assert me_data["activationPaid"] is False
    assert me_data["serviceTierMax"] == 0

    return ActorSession(actor_id=prov_id, user_id=UUID(body["user"]["id"]), headers=headers)


async def _admin_create_category_and_subcategory(
    client: AsyncClient,
    admin_headers: dict[str, str],
) -> CatalogSeed:
    suffix = secrets.token_hex(3)
    cat_name = f"Appliance Repair {suffix}"
    sub_name = f"AC Servicing {suffix}"

    cat_resp = await client.post(
        "/api/v1/admin/categories",
        headers=admin_headers,
        json={
            "categoryName": cat_name,
            "active": True,
            "description": "Home appliance maintenance",
        },
    )
    assert cat_resp.status_code == 201, cat_resp.text
    cat_id = UUID(cat_resp.json()["data"]["id"])

    sub_resp = await client.post(
        "/api/v1/admin/subcategories",
        headers=admin_headers,
        json={
            "subCategoryName": sub_name,
            "categoryId": str(cat_id),
            "isFree": True,
        },
    )
    assert sub_resp.status_code == 201, sub_resp.text
    sub_id = UUID(sub_resp.json()["data"]["id"])

    # Verify public catalog reflects both
    pub_cats = await client.get("/api/v1/catalog/categories")
    assert pub_cats.status_code == 200
    assert any(c["id"] == str(cat_id) for c in pub_cats.json())

    pub_subs = await client.get(f"/api/v1/catalog/sub-categories?categoryId={cat_id}")
    assert pub_subs.status_code == 200
    assert any(sc["id"] == str(sub_id) for sc in pub_subs.json())

    return CatalogSeed(
        category_id=cat_id,
        subcategory_id=sub_id,
        category_name=cat_name,
        subcategory_name=sub_name,
    )


async def _onboard_provider_and_publish_service(
    client: AsyncClient,
    admin_headers: dict[str, str],
    provider: ActorSession,
    catalog: CatalogSeed,
) -> UUID:
    service_payload = {
        "serviceName": "Split AC Deep Service",
        "description": "Filter cleaning and coolant check",
        "categoryId": str(catalog.category_id),
        "subCategoryId": str(catalog.subcategory_id),
        "type": "fixed",
        "serviceLocationMode": "onsite",
        "price": 750.0,
        "serviceImage": ["https://example.com/ac-service.jpg"],
    }

    # Blocked before tier/activation
    blocked_resp = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json=service_payload,
    )
    assert blocked_resp.status_code == 422

    # Admin marks manual activation (unlocks activation_paid + service_tier_max >= 1)
    act_resp = await client.post(
        "/api/v1/admin/activate-payment",
        headers=admin_headers,
        json={
            "providerId": str(provider.actor_id),
            "mode": "manual",
            "feeAmount": 500.0,
            "note": "E2E activation",
        },
    )
    assert act_resp.status_code == 200, act_resp.text
    assert act_resp.json()["status"] == "success"

    # Provider creates service (starts unapproved)
    svc_resp = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json=service_payload,
    )
    assert svc_resp.status_code == 201, svc_resp.text
    svc_data = svc_resp.json()
    svc_id = UUID(svc_data["id"])
    assert svc_data["approved"] is False

    # Admin inspects and approves service
    admin_list = await client.get(
        f"/api/v1/admin/services?providerId={provider.actor_id}",
        headers=admin_headers,
    )
    assert admin_list.status_code == 200
    assert any(s["id"] == str(svc_id) and s["approved"] is False for s in admin_list.json()["data"])

    approve_resp = await client.post(
        f"/api/v1/admin/services/{svc_id}/approve",
        headers=admin_headers,
    )
    assert approve_resp.status_code == 200, approve_resp.text
    return svc_id


async def _customer_create_booking(
    client: AsyncClient,
    customer: ActorSession,
    service_id: UUID,
    expected_provider_id: UUID,
) -> UUID:
    resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=customer.headers,
        json={
            "serviceId": str(service_id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa", "street": "Bole Atlas"},
            "description": "Unit is in living room",
            "quantity": 2,
        },
    )
    assert resp.status_code == 201, resp.text
    booking = resp.json()
    assert booking["customerId"] == str(customer.actor_id)
    assert booking["providerId"] == str(expected_provider_id)
    assert booking["serviceId"] == str(service_id)
    assert booking["status"] == "pending"
    assert float(booking["price"]) == 750.0
    assert float(booking["totalAmount"]) == 1500.0
    return UUID(booking["id"])


async def _provider_receive_and_accept_booking(
    client: AsyncClient,
    provider: ActorSession,
    customer: ActorSession,
    booking_id: UUID,
) -> None:
    list_resp = await client.get(
        "/api/v1/providers/me/bookings?isUpcoming=true",
        headers=provider.headers,
    )
    assert list_resp.status_code == 200, list_resp.text
    matched = [b for b in list_resp.json()["items"] if b["id"] == str(booking_id)]
    assert len(matched) == 1
    assert matched[0]["status"] == "pending"

    detail_resp = await client.get(
        f"/api/v1/providers/me/bookings/{booking_id}",
        headers=provider.headers,
    )
    assert detail_resp.status_code == 200, detail_resp.text
    assert detail_resp.json()["customerId"] == str(customer.actor_id)

    accept_resp = await client.post(
        f"/api/v1/providers/me/bookings/{booking_id}/accept",
        headers=provider.headers,
    )
    assert accept_resp.status_code == 200, accept_resp.text
    assert accept_resp.json()["status"] == "accepted"

    # Customer also sees accepted status
    cust_detail = await client.get(
        f"/api/v1/customers/me/bookings/{booking_id}",
        headers=customer.headers,
    )
    assert cust_detail.status_code == 200
    assert cust_detail.json()["status"] == "accepted"


async def _admin_verify_booking_status(
    client: AsyncClient,
    admin_headers: dict[str, str],
    booking_id: UUID,
    expected_status: str,
) -> int:
    list_resp = await client.get("/api/v1/admin/bookings", headers=admin_headers)
    assert list_resp.status_code == 200, list_resp.text
    listed = [b for b in list_resp.json()["data"] if b["id"] == str(booking_id)]
    assert len(listed) == 1
    assert listed[0]["status"] == expected_status

    detail_resp = await client.get(
        f"/api/v1/admin/bookings/{booking_id}",
        headers=admin_headers,
    )
    assert detail_resp.status_code == 200, detail_resp.text
    assert detail_resp.json()["data"]["status"] == expected_status

    badge_resp = await client.get("/api/v1/admin/bookings/badge-count", headers=admin_headers)
    assert badge_resp.status_code == 200
    return int(badge_resp.json()["count"])


async def _admin_verify_monitoring_and_audit_logs(
    client: AsyncClient,
    admin_headers: dict[str, str],
    customer: ActorSession,
    provider: ActorSession,
    catalog: CatalogSeed,
    service_id: UUID,
    booking_id: UUID,
) -> None:
    cust_resp = await client.get("/api/v1/admin/customers", headers=admin_headers)
    assert cust_resp.status_code == 200
    assert any(c["id"] == str(customer.actor_id) for c in cust_resp.json()["data"])

    prov_resp = await client.get("/api/v1/admin/providers", headers=admin_headers)
    assert prov_resp.status_code == 200
    assert any(p["id"] == str(provider.actor_id) for p in prov_resp.json()["data"])

    svc_resp = await client.get(
        f"/api/v1/admin/services?providerId={provider.actor_id}",
        headers=admin_headers,
    )
    assert svc_resp.status_code == 200
    assert any(s["id"] == str(service_id) and s["approved"] is True for s in svc_resp.json()["data"])

    counts_resp = await client.get("/api/v1/admin/nav-action-counts", headers=admin_headers)
    assert counts_resp.status_code == 200
    assert "counts" in counts_resp.json()

    logs_resp = await client.get("/api/v1/admin/activity-logs?limit=50", headers=admin_headers)
    assert logs_resp.status_code == 200, logs_resp.text
    logs = logs_resp.json()["data"]
    logged_pairs = {(entry["resourceType"], entry.get("resourceId")) for entry in logs}
    assert ("category", str(catalog.category_id)) in logged_pairs
    assert ("subcategory", str(catalog.subcategory_id)) in logged_pairs
    assert ("provider", str(provider.actor_id)) in logged_pairs
    assert ("service", str(service_id)) in logged_pairs
    # Keep booking_id referenced cleanly via admin booking verification
    assert booking_id is not None


@pytest.mark.asyncio
async def test_e2e_accounts_catalog_service_booking_and_admin_monitoring(
    client: AsyncClient,
    seed_admin,
):
    _, _, _, admin_token = await seed_admin()
    admin_headers = _bearer(admin_token)

    # 1. Create Customer & Provider accounts via auth signup
    customer = await _create_customer_actor(client)
    provider = await _create_provider_actor(client)

    # 2. Admin creates Category & SubCategory
    catalog = await _admin_create_category_and_subcategory(client, admin_headers)

    # 3. Admin activates Provider; Provider creates Service; Admin approves Service
    service_id = await _onboard_provider_and_publish_service(
        client, admin_headers, provider, catalog
    )

    badge_before_booking = (
        await client.get("/api/v1/admin/bookings/badge-count", headers=admin_headers)
    ).json()["count"]

    # 4. Customer books the approved Service
    booking_id = await _customer_create_booking(
        client, customer, service_id, provider.actor_id
    )

    # Admin observes pending booking & incremented pending badge count
    badge_while_pending = await _admin_verify_booking_status(
        client, admin_headers, booking_id, "pending"
    )
    assert badge_while_pending == badge_before_booking + 1

    # 5. Provider receives the pending booking and accepts it
    await _provider_receive_and_accept_booking(client, provider, customer, booking_id)

    # 6. Admin watches accepted transition, directories, counts, and audit logs
    badge_after_accept = await _admin_verify_booking_status(
        client, admin_headers, booking_id, "accepted"
    )
    assert badge_after_accept == badge_before_booking

    await _admin_verify_monitoring_and_audit_logs(
        client, admin_headers, customer, provider, catalog, service_id, booking_id
    )
