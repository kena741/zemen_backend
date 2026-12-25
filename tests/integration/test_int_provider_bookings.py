"""Integration tests for /api/v1/providers/me/bookings endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.sqlalchemy.models.identity import Handyman


@pytest.mark.asyncio
async def test_provider_bookings_requires_auth(client: AsyncClient):
    assert (await client.get("/api/v1/providers/me/bookings")).status_code == 401


@pytest.mark.asyncio
async def test_provider_bookings_forbids_customer(customer_client):
    cust_ac, _ = customer_client
    assert (await cust_ac.get("/api/v1/providers/me/bookings")).status_code == 403
    assert (await cust_ac.get("/api/v1/providers/me/bookings/earnings/monthly")).status_code == 403


@pytest.mark.asyncio
async def test_provider_bookings_list_filters_and_detail(
    provider_client,
    seed_booking,
    seed_customer,
):
    ac, prov = provider_client
    cust, _, _, _ = await seed_customer()

    b_pending = await seed_booking(provider_id=prov.id, customer_id=cust.id, status="pending")
    b_completed = await seed_booking(provider_id=prov.id, customer_id=cust.id, status="completed")
    b_other = await seed_booking(status="pending")  # owned by another provider

    # Upcoming filter
    resp_up = await ac.get("/api/v1/providers/me/bookings?isUpcoming=true")
    assert resp_up.status_code == 200
    up_ids = [i["id"] for i in resp_up.json()["items"]]
    assert str(b_pending.id) in up_ids
    assert str(b_completed.id) not in up_ids

    # Completed filter
    resp_comp = await ac.get("/api/v1/providers/me/bookings?isCompleted=true")
    assert resp_comp.status_code == 200
    comp_ids = [i["id"] for i in resp_comp.json()["items"]]
    assert str(b_completed.id) in comp_ids
    assert str(b_pending.id) not in comp_ids

    # Detail: owner 200, other provider 403, missing 404
    resp_detail = await ac.get(f"/api/v1/providers/me/bookings/{b_pending.id}")
    assert resp_detail.status_code == 200
    assert resp_detail.json()["id"] == str(b_pending.id)

    assert (await ac.get(f"/api/v1/providers/me/bookings/{b_other.id}")).status_code == 403
    assert (await ac.get(f"/api/v1/providers/me/bookings/{uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_provider_monthly_earnings(provider_client, db_session: AsyncSession, seed_booking):
    ac, prov = provider_client
    active_bk = await seed_booking(provider_id=prov.id, status="completed")
    active_bk.total_amount = Decimal("250.00")
    archived_bk = await seed_booking(provider_id=prov.id, status="completed")
    archived_bk.total_amount = Decimal("400.00")
    archived_bk.is_archived = True
    await db_session.flush()
    year = active_bk.booking_date.year

    # Default excludes archived completed bookings
    resp = await ac.get(f"/api/v1/providers/me/bookings/earnings/monthly?year={year}")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert sum(row["completedBookingsCount"] for row in data) == 1
    assert sum(row["totalEarnings"] for row in data) == 250.0

    # includeArchived=true includes archived completed bookings
    resp_arch = await ac.get(
        f"/api/v1/providers/me/bookings/earnings/monthly?year={year}&includeArchived=true"
    )
    assert resp_arch.status_code == 200
    arch_data = resp_arch.json()
    assert sum(row["completedBookingsCount"] for row in arch_data) == 2
    assert sum(row["totalEarnings"] for row in arch_data) == 650.0

    # is_archived=true alias also works
    resp_alias = await ac.get(
        f"/api/v1/providers/me/bookings/earnings/monthly?year={year}&is_archived=true"
    )
    assert resp_alias.status_code == 200
    assert sum(row["completedBookingsCount"] for row in resp_alias.json()) == 2


@pytest.mark.asyncio
async def test_provider_booking_full_lifecycle_otp_proof_and_handyman(
    provider_client,
    db_session: AsyncSession,
    seed_booking,
    seed_customer,
):
    ac, prov = provider_client
    cust, _, _, _ = await seed_customer()
    bk = await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="pending",
        otp="654321",
    )

    hm = Handyman(
        id=uuid4(),
        provider_id=prov.id,
        first_name="Abebe",
        last_name="Kebede",
        active=True,
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(hm)
    await db_session.flush()

    # 1. Accept
    resp_acc = await ac.post(f"/api/v1/providers/me/bookings/{bk.id}/accept")
    assert resp_acc.status_code == 200
    assert resp_acc.json()["status"] == "accepted"

    # 2. Assign handyman
    resp_hm = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/assign-handyman",
        json={"handymanId": str(hm.id)},
    )
    assert resp_hm.status_code == 200
    assert resp_hm.json()["handymanId"] == str(hm.id)

    # 3. Start -> Hold -> Resume -> Complete (with OTP)
    resp_start = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/status",
        json={"status": "on_going"},
    )
    assert resp_start.status_code == 200
    assert resp_start.json()["status"] == "on_going"

    resp_hold = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/status",
        json={"status": "hold", "reason": "Waiting for parts"},
    )
    assert resp_hold.status_code == 200
    assert resp_hold.json()["status"] == "hold"

    resp_resume = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/status",
        json={"status": "on_going"},
    )
    assert resp_resume.status_code == 200
    assert resp_resume.json()["status"] == "on_going"

    # 4. Service proof
    resp_proof = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/service-proof",
        json={"serviceProof": {"before": ["https://example.com/b.jpg"], "after": ["https://example.com/a.jpg"]}},
    )
    assert resp_proof.status_code == 200
    assert resp_proof.json()["serviceProof"]["before"] == ["https://example.com/b.jpg"]

    # 5. Verify OTP (unauthenticated endpoint)
    resp_otp_ok = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/verify-otp",
        json={"otp": "654321"},
    )
    assert resp_otp_ok.status_code == 200
    assert resp_otp_ok.json() == {"valid": True}

    # 6. Complete with wrong OTP -> 422, then valid OTP -> 200
    resp_bad_comp = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/status",
        json={"status": "completed", "otp": "000000"},
    )
    assert resp_bad_comp.status_code == 422

    resp_comp = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/status",
        json={"status": "completed", "otp": "654321"},
    )
    assert resp_comp.status_code == 200
    assert resp_comp.json()["status"] == "completed"
    assert resp_comp.json()["paymentCompleted"] is True


@pytest.mark.asyncio
async def test_provider_decline_and_refund_on_decline(
    provider_client,
    db_session: AsyncSession,
    seed_booking,
    seed_customer,
    monkeypatch,
):
    ac, prov = provider_client
    cust, _, _, _ = await seed_customer()
    bk = await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="pending",
        payment_status="payment_completed",
    )
    monkeypatch.setattr(
        MobileBookingRepository,
        "get_escrow_amount",
        AsyncMock(return_value=Decimal("550.00")),
    )
    refund_mock = AsyncMock()
    monkeypatch.setattr(
        MobileBookingRepository,
        "credit_customer_wallet_refund",
        refund_mock,
    )

    resp_dec = await ac.post(
        f"/api/v1/providers/me/bookings/{bk.id}/decline",
        json={"reason": "Fully booked"},
    )
    assert resp_dec.status_code == 200
    assert resp_dec.json()["status"] == "declined"

    resp_ref = await ac.post(f"/api/v1/providers/me/bookings/{bk.id}/refund-on-decline")
    assert resp_ref.status_code == 200
    assert resp_ref.json()["status"] == "success"
    assert resp_ref.json()["refunded_amount"] == 550.0
    refund_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_provider_booking_in_progress_hold_extra_payment_approval_flow(
    provider_client,
    seed_booking,
    seed_customer,
):
    ac, prov = provider_client
    cust, _, _, _ = await seed_customer()
    bk = await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="pending",
        otp="112233",
    )

    # pending -> accepted -> in_progress -> hold -> pending_extra_payment -> pending_approval -> completed
    assert (await ac.post(f"/api/v1/providers/me/bookings/{bk.id}/accept")).status_code == 200

    for target, payload in (
        ("in_progress", {"status": "in_progress"}),
        ("hold", {"status": "hold", "reason": "Waiting on materials"}),
        ("pending_extra_payment", {"status": "pending_extra_payment"}),
        ("pending_approval", {"status": "pending_approval"}),
        ("completed", {"status": "completed", "otp": "112233"}),
    ):
        resp = await ac.post(f"/api/v1/providers/me/bookings/{bk.id}/status", json=payload)
        assert resp.status_code == 200, f"Failed {target}: {resp.text}"
        assert resp.json()["status"] == target

    # Also verify skipping hold: in_progress -> pending_approval -> completed
    bk2 = await seed_booking(provider_id=prov.id, customer_id=cust.id, status="accepted", otp="445566")
    for target, payload in (
        ("in_progress", {"status": "in_progress"}),
        ("pending_approval", {"status": "pending_approval"}),
        ("completed", {"status": "completed", "otp": "445566"}),
    ):
        resp = await ac.post(f"/api/v1/providers/me/bookings/{bk2.id}/status", json=payload)
        assert resp.status_code == 200, f"Failed {target}: {resp.text}"
        assert resp.json()["status"] == target
