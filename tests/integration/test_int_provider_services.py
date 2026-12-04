"""Integration tests for ServiceRepository and /api/v1/providers/me/services."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.catalog import ServiceDomain
from app.persistence.repositories.service_repo import ServiceRepository


# ============================================================
#  Repository Integration Tests (real test Postgres DB)
# ============================================================


@pytest.mark.asyncio
async def test_service_repo_crud_and_enrichment(
    db_session: AsyncSession,
    seed_provider,
    seed_category,
    seed_subcategory,
):
    prov, _, _, _ = await seed_provider(service_tier_max=5)
    cat = await seed_category(name="Electrical")
    subcat = await seed_subcategory(category_id=cat.id, name="Wiring")
    repo = ServiceRepository(db_session)

    sid = uuid4()
    domain = ServiceDomain(
        id=sid,
        provider_id=prov.id,
        service_name="Home Rewiring",
        category_id=cat.id,
        sub_category_id=subcat.id,
        price=500.0,
        discount=25.5,
        type="flexible",
        pricing_type="RECURRING",
        service_location_mode="onsite",
        service_image=[{"url": "https://example.com/wire.jpg", "sort_order": 0, "is_primary": True}],
        location={"geohash": "scee7x74ktkw", "geopoint": {"latitude": 9.04903, "longitude": 38.8300029}},
        created_at=datetime.now(timezone.utc),
    )

    created = await repo.create_service(domain)
    assert created.id == sid
    assert created.category_name == "Electrical"
    assert created.sub_category_name == "Wiring"
    assert created.discount == 25.5
    assert created.pricing_type == "RECURRING"
    assert created.location["geohash"] == "scee7x74ktkw"

    # Update fields (owner vs non-owner)
    other_prov_id = uuid4()
    assert await repo.update_service_fields(sid, other_prov_id, {"price": Decimal("999")}) is None

    updated = await repo.update_service_fields(sid, prov.id, {"price": Decimal("600"), "active": False})
    assert updated is not None
    assert updated.price == 600.0
    assert updated.active is False

    # Count active & soft-delete
    assert await repo.count_active_by_provider(prov.id) == 1
    assert await repo.delete_service(sid, other_prov_id) is False
    assert await repo.delete_service(sid, prov.id) is True
    assert await repo.count_active_by_provider(prov.id) == 0

    assert len(await repo.list_services(include_archived=False, provider_id=prov.id)) == 0
    assert len(await repo.list_services(include_archived=True, provider_id=prov.id)) == 1


@pytest.mark.asyncio
async def test_service_repo_likes_and_favourites(
    db_session: AsyncSession,
    seed_user,
    seed_service,
):
    user_id, _ = await seed_user()
    svc = await seed_service(approved=True, status=True)
    repo = ServiceRepository(db_session)

    liked = await repo.toggle_like(svc.id, user_id)
    assert liked is not None
    assert str(user_id) in liked.liked_user

    favs = await repo.list_favourites(user_id)
    assert [f.id for f in favs] == [svc.id]

    unliked = await repo.toggle_like(svc.id, user_id)
    assert unliked is not None
    assert str(user_id) not in unliked.liked_user
    assert await repo.list_favourites(user_id) == []


# ============================================================
#  API -> Service -> Repository Integration Tests
# ============================================================


@pytest.mark.asyncio
async def test_provider_services_requires_auth(client: AsyncClient):
    resp_unauth = await client.get("/api/v1/providers/me/services")
    assert resp_unauth.status_code == 401


@pytest.mark.asyncio
async def test_provider_services_forbids_customer(customer_client):
    cust_ac, _ = customer_client
    resp_cust = await cust_ac.get("/api/v1/providers/me/services")
    assert resp_cust.status_code == 403


@pytest.mark.asyncio
async def test_provider_services_full_lifecycle(
    provider_client,
    seed_provider,
    seed_category,
    seed_subcategory,
):
    ac, prov = provider_client
    prov.service_tier_max = 2  # grant tier quota in session
    cat = await seed_category(name="Cleaning")
    subcat = await seed_subcategory(category_id=cat.id, name="Sofa Cleaning")

    # 1. Rejects forbidden/invalid inputs at schema validation (422)
    bad_payload = {
        "serviceName": "Sofa Wash",
        "categoryId": str(cat.id),
        "subCategoryId": str(subcat.id),
        "price": 200,
        "approved": True,  # forbidden via extra="forbid"
    }
    resp_forbidden = await ac.post("/api/v1/providers/me/services", json=bad_payload)
    assert resp_forbidden.status_code == 422

    bad_loc_payload = {
        "serviceName": "Sofa Wash",
        "categoryId": str(cat.id),
        "subCategoryId": str(subcat.id),
        "price": 200,
        "location": {"latitude": 9.0},  # missing longitude
    }
    resp_bad_loc = await ac.post("/api/v1/providers/me/services", json=bad_loc_payload)
    assert resp_bad_loc.status_code == 422

    # 2. Create valid service (201)
    create_payload = {
        "serviceName": "Sofa Wash",
        "description": "Deep steam wash",
        "categoryId": str(cat.id),
        "subCategoryId": str(subcat.id),
        "type": "fixed",
        "pricing_type": "ONE_TIME",
        "price": 300,
        "discount": 15,
        "serviceImage": ["https://example.com/sofa.jpg"],
        "location": {"latitude": 9.018507, "longitude": 38.7988042},
    }
    resp_create = await ac.post("/api/v1/providers/me/services", json=create_payload)
    assert resp_create.status_code == 201
    created = resp_create.json()
    service_id = created["id"]
    assert created["serviceName"] == "Sofa Wash"
    assert created["serviceLocationMode"] == "onsite"
    assert created["discount"] == 15.0
    assert created["approved"] is False
    assert created["location"]["geopoint"]["latitude"] == 9.018507
    assert created["serviceImage"][0]["url"] == "https://example.com/sofa.jpg"

    # 3. List & Get own service (200)
    resp_list = await ac.get("/api/v1/providers/me/services")
    assert resp_list.status_code == 200
    assert [s["id"] for s in resp_list.json()] == [service_id]

    resp_get = await ac.get(f"/api/v1/providers/me/services/{service_id}")
    assert resp_get.status_code == 200
    assert resp_get.json()["categoryName"] == "Cleaning"

    # 4. Patch service (200) and reject forbidden patch (422)
    resp_patch_bad = await ac.patch(
        f"/api/v1/providers/me/services/{service_id}",
        json={"feature": True},
    )
    assert resp_patch_bad.status_code == 422

    resp_patch = await ac.patch(
        f"/api/v1/providers/me/services/{service_id}",
        json={"price": 350, "active": False},
    )
    assert resp_patch.status_code == 200
    assert resp_patch.json()["price"] == 350.0
    assert resp_patch.json()["active"] is False

    # 5. Soft-delete service (204)
    resp_del = await ac.delete(f"/api/v1/providers/me/services/{service_id}")
    assert resp_del.status_code == 204

    resp_list_after = await ac.get("/api/v1/providers/me/services")
    assert resp_list_after.status_code == 200
    assert resp_list_after.json() == []

    resp_list_archived = await ac.get("/api/v1/providers/me/services?includeArchived=true")
    assert resp_list_archived.status_code == 200
    assert [s["id"] for s in resp_list_archived.json()] == [service_id]


@pytest.mark.asyncio
async def test_provider_cannot_access_other_providers_service(
    provider_client,
    seed_service,
):
    ac, _ = provider_client
    other_svc = await seed_service(service_name="Other Provider Svc")

    assert (await ac.get(f"/api/v1/providers/me/services/{other_svc.id}")).status_code == 404
    assert (
        await ac.patch(f"/api/v1/providers/me/services/{other_svc.id}", json={"price": 999})
    ).status_code == 404
    assert (await ac.delete(f"/api/v1/providers/me/services/{other_svc.id}")).status_code == 404
