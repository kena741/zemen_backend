"""Integration tests for /api/v1/customers/me/bookings endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.booking import ServiceOffer
from app.persistence.sqlalchemy.models.finance import Payment


@pytest.mark.asyncio
async def test_customer_bookings_requires_auth(client: AsyncClient):
    assert (await client.get("/api/v1/customers/me/bookings")).status_code == 401


@pytest.mark.asyncio
async def test_customer_bookings_forbids_provider_without_customer_profile(provider_client):
    prov_ac, _ = provider_client
    assert (await prov_ac.get("/api/v1/customers/me/bookings")).status_code == 403


@pytest.mark.asyncio
async def test_customer_bookings_list_filters_and_detail(
    customer_client,
    seed_booking,
    seed_customer,
):
    ac, cust = customer_client
    other_cust, _, _, _ = await seed_customer()

    b_pending = await seed_booking(customer_id=cust.id, status="pending")
    b_completed = await seed_booking(customer_id=cust.id, status="completed")
    b_other = await seed_booking(customer_id=other_cust.id, status="pending")

    # Upcoming filter
    resp_up = await ac.get("/api/v1/customers/me/bookings?isUpcoming=true")
    assert resp_up.status_code == 200
    up_ids = [i["id"] for i in resp_up.json()["items"]]
    assert str(b_pending.id) in up_ids
    assert str(b_completed.id) not in up_ids

    # Completed filter
    resp_comp = await ac.get("/api/v1/customers/me/bookings?isCompleted=true")
    assert resp_comp.status_code == 200
    comp_ids = [i["id"] for i in resp_comp.json()["items"]]
    assert str(b_completed.id) in comp_ids
    assert str(b_pending.id) not in comp_ids

    # Detail: owner 200, other customer 403, missing 404
    resp_detail = await ac.get(f"/api/v1/customers/me/bookings/{b_pending.id}")
    assert resp_detail.status_code == 200
    assert resp_detail.json()["id"] == str(b_pending.id)

    assert (await ac.get(f"/api/v1/customers/me/bookings/{b_other.id}")).status_code == 403
    assert (await ac.get(f"/api/v1/customers/me/bookings/{uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_customer_create_and_delete_unpaid_booking(
    customer_client,
    seed_provider,
    seed_service,
):
    ac, cust = customer_client
    prov, _, _, _ = await seed_provider()
    svc = await seed_service(provider_id=prov.id, price=Decimal("450.00"))

    # Tampered fields (price / status / paymentCompleted) are rejected with 422
    tampered_resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa", "street": "Bole"},
            "price": 1.0,
            "paymentCompleted": True,
        },
    )
    assert tampered_resp.status_code == 422

    # Minimal valid payload: server derives providerId, serviceName, price, totalAmount, and status
    payload = {
        "serviceId": str(svc.id),
        "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        "bookingAddress": {"city": "Addis Ababa", "street": "Bole"},
        "description": "Please call upon arrival",
        "quantity": 2,
    }
    create_resp = await ac.post("/api/v1/customers/me/bookings", json=payload)
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    assert created["customerId"] == str(cust.id)
    assert created["providerId"] == str(prov.id)
    assert created["serviceId"] == str(svc.id)
    assert created["serviceName"] == svc.service_name
    assert float(created["price"]) == 450.0
    assert float(created["subTotal"]) == 900.0
    assert float(created["totalAmount"]) == 900.0
    assert created["status"] == "pending"
    assert created["paymentStatus"] == "pending_payment"
    assert created["paymentCompleted"] is False

    del_resp = await ac.delete(f"/api/v1/customers/me/bookings/{created['id']}/unpaid")
    assert del_resp.status_code == 204
    assert (await ac.get(f"/api/v1/customers/me/bookings/{created['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_customer_cancel_booking_cancels_linked_pending_offer(
    customer_client,
    db_session: AsyncSession,
    seed_provider,
    seed_service,
    seed_booking,
):
    ac, cust = customer_client
    prov, _, _, _ = await seed_provider()
    svc = await seed_service(provider_id=prov.id, allows_custom_offer=True)
    bk = await seed_booking(provider_id=prov.id, customer_id=cust.id, service_id=svc.id, status="pending")

    now = datetime.now(timezone.utc)
    offer = ServiceOffer(
        id=uuid4(),
        service_id=svc.id,
        customer_id=cust.id,
        provider_id=prov.id,
        offered_price=Decimal("400.00"),
        status="pending",
        booking_id=bk.id,
        created_at=now,
        updated_at=now,
    )
    db_session.add(offer)
    await db_session.flush()

    resp = await ac.post(
        f"/api/v1/customers/me/bookings/{bk.id}/cancel",
        json={"reason": "No longer needed"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"
    assert resp.json()["reason"] == "No longer needed"

    refreshed_offer = (
        await db_session.execute(select(ServiceOffer).where(ServiceOffer.id == offer.id))
    ).scalar_one()
    assert refreshed_offer.status == "cancelled"


@pytest.mark.asyncio
async def test_customer_complete_booking_transitions_and_guards(
    customer_client,
    seed_provider,
    seed_customer,
    seed_booking,
):
    ac, cust = customer_client
    prov, _, _, prov_token = await seed_provider()
    other_cust, _, _, _ = await seed_customer()

    bk_ongoing = await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="on_going",
    )
    bk_pending = await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="pending",
    )
    bk_other = await seed_booking(
        provider_id=prov.id,
        customer_id=other_cust.id,
        status="on_going",
    )

    resp = await ac.post(f"/api/v1/customers/me/bookings/{bk_ongoing.id}/complete")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    assert body["endTime"] is not None
    assert body["paymentCompleted"] is False

    # Pending booking cannot be completed by customer -> 400
    assert (
        await ac.post(f"/api/v1/customers/me/bookings/{bk_pending.id}/complete")
    ).status_code == 400
    # Other customer's booking -> 403
    assert (
        await ac.post(f"/api/v1/customers/me/bookings/{bk_other.id}/complete")
    ).status_code == 403
    # Provider role rejected on customer endpoint -> 403
    assert (
        await ac.post(
            f"/api/v1/customers/me/bookings/{bk_ongoing.id}/complete",
            headers={"Authorization": f"Bearer {prov_token}"},
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_customer_pay_wallet_success_and_insufficient_balance(
    customer_client,
    db_session: AsyncSession,
    seed_provider,
    seed_booking,
):
    ac, cust = customer_client
    prov, _, _, _ = await seed_provider()
    bk = await seed_booking(provider_id=prov.id, customer_id=cust.id, status="accepted")

    # Insufficient wallet balance (default 0) -> 409
    fail_resp = await ac.post(f"/api/v1/customers/me/bookings/{bk.id}/pay-wallet")
    assert fail_resp.status_code == 409

    # Top up customer wallet and pay -> 200
    cust.wallet_amount = Decimal("1000.00")
    await db_session.flush()

    ok_resp = await ac.post(f"/api/v1/customers/me/bookings/{bk.id}/pay-wallet")
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["ok"] is True
    assert body["bookingId"] == str(bk.id)
    assert body["newBalance"] < 1000.0


@pytest.mark.asyncio
async def test_customer_prepayment_and_recurring_booking_flow(
    customer_client,
    db_session: AsyncSession,
    seed_provider,
    seed_service,
):
    ac, cust = customer_client
    prov, _, _, _ = await seed_provider(activation_paid=True)
    svc = await seed_service(
        provider_id=prov.id,
        price=Decimal("1000.00"),
        pre_payment=True,
        pre_payment_percent=30.0,
        pricing_type="RECURRING",
        billing_interval="month",
        billing_interval_count=1,
    )

    # Create booking -> totalAmount is 30% deposit (300.00) and recurring period is populated
    resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa", "street": "Kazanchis"},
        },
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert float(created["subTotal"]) == 1000.0
    assert float(created["totalAmount"]) == 300.0
    assert created["currentPeriodStart"] is not None
    assert created["currentPeriodEnd"] is not None
    assert created["serviceDetails"]["prePayment"] is True
    assert created["serviceDetails"]["fullTotalAmount"] == 1000.0
    assert created["serviceDetails"]["prePaymentAmount"] == 300.0
    assert created["serviceDetails"]["remainingAmount"] == 700.0

    # Pay deposit then remaining balance via wallet
    cust.wallet_amount = Decimal("1200.00")
    await db_session.flush()

    dep_resp = await ac.post(f"/api/v1/customers/me/bookings/{created['id']}/pay-wallet")
    assert dep_resp.status_code == 200
    assert float(dep_resp.json()["amount"]) == 300.0
    assert dep_resp.json()["newBalance"] == 900.0

    rem_resp = await ac.post(
        f"/api/v1/customers/me/bookings/{created['id']}/pay-wallet",
        json={"remainingBalance": True},
    )
    assert rem_resp.status_code == 200
    assert float(rem_resp.json()["amount"]) == 700.0
    assert rem_resp.json()["newBalance"] == 200.0

    # Option A: both deposit and remaining balance are recorded in payments table
    pay_rows = (
        await db_session.execute(
            select(Payment)
            .where(Payment.booking_id == created["id"])
            .order_by(Payment.created_at.asc())
        )
    ).scalars().all()
    assert len(pay_rows) == 2
    assert [float(p.amount) for p in pay_rows] == [300.0, 700.0]
    assert all(p.status == "payment_completed" and p.payment_method == "wallet" for p in pay_rows)


@pytest.mark.asyncio
async def test_customer_create_booking_rejects_past_date_and_unactivated_provider(
    customer_client,
    seed_provider,
    seed_service,
):
    ac, _ = customer_client
    prov_active, _, _, _ = await seed_provider(activation_paid=True)
    svc_active = await seed_service(provider_id=prov_active.id)

    past_resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc_active.id),
            "bookingDate": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa"},
        },
    )
    assert past_resp.status_code == 422

    prov_unpaid, _, _, _ = await seed_provider(activation_paid=False)
    svc_unpaid = await seed_service(provider_id=prov_unpaid.id)

    unpaid_resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc_unpaid.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa"},
        },
    )
    assert unpaid_resp.status_code == 422


@pytest.mark.asyncio
async def test_customer_booking_notifications_wait_for_payment_except_post_job(
    customer_client,
    seed_provider,
    seed_service,
    db_session: AsyncSession,
):
    from app.persistence.sqlalchemy.models.social import Notification

    ac, cust = customer_client
    prov, _, _, _ = await seed_provider(activation_paid=True)
    svc = await seed_service(provider_id=prov.id, price=Decimal("400.00"))
    cust.wallet_amount = Decimal("2000.00")
    await db_session.flush()

    # 1. Standard prepaid booking: no provider notification at creation
    prepaid_resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa"},
        },
    )
    assert prepaid_resp.status_code == 201, prepaid_resp.text
    prepaid_id = prepaid_resp.json()["id"]

    notifs_before = (
        await db_session.execute(
            select(Notification).where(Notification.booking_id == prepaid_id)
        )
    ).scalars().all()
    assert notifs_before == []

    # Paying sends single combined booking_created to provider + booking_payment_confirmed to customer
    pay_resp = await ac.post(f"/api/v1/customers/me/bookings/{prepaid_id}/pay-wallet")
    assert pay_resp.status_code == 200
    notifs_after = (
        await db_session.execute(
            select(Notification).where(Notification.booking_id == prepaid_id)
        )
    ).scalars().all()
    assert sorted((n.recipient_role, n.type) for n in notifs_after) == [
        ("customer", "booking_payment_confirmed"),
        ("provider", "booking_created"),
    ]

    # 2. postJob=True booking: provider IS notified immediately at creation
    post_resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa"},
            "postJob": True,
        },
    )
    assert post_resp.status_code == 201, post_resp.text
    post_id = post_resp.json()["id"]

    post_notifs_before = (
        await db_session.execute(
            select(Notification).where(Notification.booking_id == post_id)
        )
    ).scalars().all()
    assert [(n.recipient_role, n.type) for n in post_notifs_before] == [
        ("provider", "booking_created"),
    ]

    # Paying postJob booking sends booking_payment_received (not duplicate booking_created)
    post_pay = await ac.post(f"/api/v1/customers/me/bookings/{post_id}/pay-wallet")
    assert post_pay.status_code == 200
    post_notifs_after = (
        await db_session.execute(
            select(Notification).where(Notification.booking_id == post_id)
        )
    ).scalars().all()
    assert sorted((n.recipient_role, n.type) for n in post_notifs_after) == [
        ("customer", "booking_payment_confirmed"),
        ("provider", "booking_created"),
        ("provider", "booking_payment_received"),
    ]


@pytest.mark.asyncio
async def test_customer_price_200_prepayment_10_percent_with_taxes_disabled(
    customer_client,
    db_session: AsyncSession,
    seed_provider,
    seed_service,
    monkeypatch,
):
    from app.core.services import chapa_client
    from app.core.services.chapa_client import ChapaInitializeResult, ChapaVerifyResult
    from app.persistence.sqlalchemy.models.config import CountryTax

    ac, cust = customer_client
    prov, _, _, _ = await seed_provider(activation_paid=True)
    svc = await seed_service(
        provider_id=prov.id,
        price=Decimal("200.00"),
        pre_payment=True,
        pre_payment_percent=10.0,
    )

    # Seed active country taxes (VAT 15%, Service 6.5%) + Chapa 2.5% fee
    now = datetime.now(timezone.utc)
    db_session.add_all(
        [
            CountryTax(id=991001, created_at=now, active=True, country="Ethiopia", name="Chapa", value=Decimal("2.5"), is_fix=False, type="percentage"),
            CountryTax(id=991002, created_at=now, active=True, country="Ethiopia", name="Service", value=Decimal("6.5"), is_fix=False, type="percentage"),
            CountryTax(id=991003, created_at=now, active=True, country="Ethiopia", name="VAT", value=Decimal("15"), is_fix=False, type="percentage"),
        ]
    )
    await db_session.flush()

    # 1. Create booking -> country taxes skipped, initial due = 20.00, remaining = 180.00
    create_resp = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa", "country": "Ethiopia"},
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    bk = create_resp.json()
    assert float(bk["subTotal"]) == 200.0
    assert float(bk["totalAmount"]) == 20.0
    assert bk["taxList"] == []
    assert bk["serviceDetails"]["fullTotalAmount"] == 200.0
    assert bk["serviceDetails"]["prePaymentAmount"] == 20.0
    assert bk["serviceDetails"]["remainingAmount"] == 180.0

    # 2. Chapa checkout charges: initial = 20.00 + 2.5% (0.50) = 20.50; remaining = 180.00 + 2.5% (4.50) = 184.50
    chapa_amounts: list[Decimal] = []

    async def fake_init(**kwargs):
        chapa_amounts.append(Decimal(str(kwargs["amount"])))
        return ChapaInitializeResult(
            tx_ref=kwargs["tx_ref"],
            checkout_url="https://checkout.chapa.co/test",
            status="success",
            message="Hosted Link",
        )

    async def fake_verify(tx_ref, http=None):
        return ChapaVerifyResult(tx_ref=tx_ref, amount=chapa_amounts[-1], currency="ETB", raw_status="success")

    monkeypatch.setattr(chapa_client, "initialize_transaction", fake_init)
    monkeypatch.setattr(chapa_client, "verify_tx_ref", fake_verify)

    init_chapa = await ac.post("/api/v1/payments/chapa/initialize", json={"bookingId": bk["id"]})
    assert init_chapa.status_code == 200, init_chapa.text
    assert chapa_amounts[-1] == Decimal("20.50")

    verify_init = await ac.post(
        "/api/v1/payments/chapa/verify",
        json={"txRef": init_chapa.json()["txRef"], "bookingId": bk["id"]},
    )
    assert verify_init.status_code == 200, verify_init.text

    rem_chapa = await ac.post(
        "/api/v1/payments/chapa/initialize",
        json={"bookingId": bk["id"], "remainingBalance": True},
    )
    assert rem_chapa.status_code == 200, rem_chapa.text
    assert chapa_amounts[-1] == Decimal("184.50")

    verify_rem = await ac.post(
        "/api/v1/payments/chapa/verify",
        json={
            "txRef": rem_chapa.json()["txRef"],
            "bookingId": bk["id"],
            "remainingBalance": True,
        },
    )
    assert verify_rem.status_code == 200, verify_rem.text

    # 3. Wallet payments (no Chapa gateway fee): initial = 20.00, remaining = 180.00
    create_w = await ac.post(
        "/api/v1/customers/me/bookings",
        json={
            "serviceId": str(svc.id),
            "bookingDate": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "bookingAddress": {"city": "Addis Ababa", "country": "Ethiopia"},
        },
    )
    assert create_w.status_code == 201
    bk_w_id = create_w.json()["id"]

    cust.wallet_amount = Decimal("500.00")
    await db_session.flush()

    w1 = await ac.post(f"/api/v1/customers/me/bookings/{bk_w_id}/pay-wallet")
    assert w1.status_code == 200
    assert float(w1.json()["amount"]) == 20.0
    assert w1.json()["newBalance"] == 480.0

    w2 = await ac.post(
        f"/api/v1/customers/me/bookings/{bk_w_id}/pay-wallet",
        json={"remainingBalance": True},
    )
    assert w2.status_code == 200
    assert float(w2.json()["amount"]) == 180.0
    assert w2.json()["newBalance"] == 300.0
