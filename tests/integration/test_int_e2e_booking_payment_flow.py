"""Live Chapa + Telebirr/Wallet E2E integration test across onboarding, catalog, bookings, and payments.

Uses the real Chapa sandbox API (`https://api.chapa.co/v1/transaction/*` with `CHAPA_SECRET_KEY`)
and completes every returned `checkout_url` on `https://checkout.chapa.co` using the test phone
number `0900123456` (and OTP `12345` when prompted), with zero mocking of `chapa_client`.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.services import telebirr_payment_service as tb_pay_mod
from app.core.services.telebirr_client import ResolvedTelebirrConfig, TelebirrOrderStatus
from app.persistence.sqlalchemy.models import (
    BookedService,
    Coupon,
    CountryTax,
    Customer,
    Payment,
    Provider,
    Service,
    ServiceTierPayment,
    Subscription,
    WalletTransaction,
)

CHAPA_TEST_PHONE_NUMBER = "0900123456"
CHAPA_TEST_OTP = "12345"


@dataclass(frozen=True)
class ActorSession:
    """Authenticated actor context returned by auth signup/login endpoints."""

    actor_id: UUID
    user_id: UUID
    email: str
    phone: str
    headers: dict[str, str]


@dataclass(frozen=True)
class MarketplaceContext:
    """Complete seeded marketplace state created via real HTTP API calls."""

    customer: ActorSession
    provider: ActorSession
    admin_headers: dict[str, str]
    category_id: UUID
    subcategory_id: UUID
    plan_id: int
    normal_service_id: UUID
    prepayment_service_id: UUID
    custom_service_id: UUID
    recurring_service_id: UUID


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _sign_chapa_webhook(payload: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(payload).encode("utf-8")
    key = (settings.CHAPA_WEBHOOK_SECRET or settings.CHAPA_SECRET_KEY or "").strip()
    assert key, "CHAPA_WEBHOOK_SECRET or CHAPA_SECRET_KEY must be set to sign webhooks"
    sig = hmac.new(key.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return raw, {"Content-Type": "application/json", "Chapa-Signature": sig}


def _future_booking_iso(days: int = 3) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


async def _post_chapa_init(
    client: AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any],
    attempts: int = 6,
) -> httpx.Response:
    """Call a Chapa initialize endpoint, honoring Chapa's 429 cooldown window if hit."""
    resp: httpx.Response | None = None
    for attempt in range(attempts):
        resp = await client.post(url, headers=headers, json=json_body)
        if resp.status_code == 200:
            return resp
        if "(429)" in resp.text and attempt < attempts - 1:
            m = re.search(r"in\s+-?(\d+(?:\.\d+)?)\s+seconds", resp.text)
            wait_s = abs(float(m.group(1))) + 2.0 if m else 15.0 * (attempt + 1)
            await asyncio.sleep(min(max(wait_s, 5.0), 70.0))
            continue
        return resp
    assert resp is not None
    return resp


async def _complete_live_chapa_checkout(
    checkout_url: str,
    *,
    phone_number: str = CHAPA_TEST_PHONE_NUMBER,
    otp: str = CHAPA_TEST_OTP,
) -> None:
    """Complete a real Chapa sandbox checkout page using phone_number and OTP if requested."""
    async with httpx.AsyncClient(follow_redirects=True, timeout=30) as web:
        page_resp = await web.get(checkout_url)
        assert page_resp.status_code == 200, f"Checkout page load failed: {page_resp.status_code}"

        match = re.search(r'data-page="(.*?)"', page_resp.text)
        assert match is not None, "Missing Chapa Inertia data-page payload on checkout URL"
        props = json.loads(html.unescape(match.group(1)))["props"]

        form_data = {
            "type": "test",
            "test_method": "mobile",
            "crf": str(props["crf"]),
            "status": "" if props["link"].get("status") is None else str(props["link"]["status"]),
            "_token": props["csrf"],
            "amount": str(props["link"]["amount"]),
            "mobile": phone_number,
        }
        submit_resp = await web.post(props["test_route"], data=form_data)
        assert submit_resp.status_code == 200, f"Checkout form submit failed: {submit_resp.status_code}"

        # If Chapa responds with an interactive OTP step instead of direct receipt redirect, submit OTP.
        if "test-payment-receipt" not in str(submit_resp.url):
            otp_match = re.search(r'data-page="(.*?)"', submit_resp.text)
            if otp_match is not None:
                otp_props = json.loads(html.unescape(otp_match.group(1))).get("props", {})
                route_to = otp_props.get("routeTo")
                if route_to:
                    otp_resp = await web.post(
                        route_to,
                        data={
                            "_token": otp_props.get("csrf", props["csrf"]),
                            "trx_ref": otp_props.get("trx_ref", props["link"].get("ref_id", "")),
                            "otp": otp,
                        },
                    )
                    assert otp_resp.status_code == 200


def _install_telebirr_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Decimal]:
    """Patch Telebirr config, checkout creation, and order query for Telebirr route coverage."""
    orders: dict[str, Decimal] = {}
    cfg = ResolvedTelebirrConfig(
        fabric_app_id="fab-e2e",
        app_secret="sec-e2e",
        merchant_app_id="mapp-e2e",
        merchant_code="mcode-e2e",
        private_key="-----BEGIN PRIVATE KEY-----\nX\n-----END PRIVATE KEY-----\n",
        base_url="https://telebirr.example.test",
        web_base_url="https://telebirr.example.test/pay?",
        notify_url="https://api.example.test/api/v1/payments/telebirr/notify",
        verify_ssl=False,
    )

    async def fake_config(_self: Any) -> ResolvedTelebirrConfig:
        return cfg

    async def fake_create_checkout(**kwargs: Any) -> SimpleNamespace:
        merch_order_id = kwargs["merch_order_id"]
        amt = Decimal(str(kwargs["amount"])).quantize(Decimal("0.01"))
        orders[merch_order_id] = amt
        return SimpleNamespace(
            checkout_url=f"https://telebirr.example.test/checkout/{merch_order_id}",
            raw_request=f"appid=mapp-e2e&merch_order_id={merch_order_id}",
            merch_order_id=merch_order_id,
            prepay_id=f"prepay_{merch_order_id[:12]}",
            merchant_app_id="mapp-e2e",
            merch_code="mcode-e2e",
            amount=f"{amt:.2f}",
        )

    async def fake_query_order_status(*, config: Any, merch_order_id: str) -> TelebirrOrderStatus:
        amt = orders.get(merch_order_id, Decimal("0.00"))
        return TelebirrOrderStatus(
            paid=True,
            failed=False,
            trade_status="PAY_SUCCESS",
            amount=f"{amt:.2f}",
            payment_order_id=f"tb_ord_{merch_order_id[:10]}",
            merch_order_id=merch_order_id,
            trans_id=f"tb_tx_{merch_order_id[:10]}",
        )

    monkeypatch.setattr(tb_pay_mod.TelebirrPaymentService, "_config", fake_config)
    monkeypatch.setattr(tb_pay_mod, "create_checkout", fake_create_checkout)
    monkeypatch.setattr(tb_pay_mod, "query_order_status", fake_query_order_status)
    return orders


async def _signup_and_login_customer(client: AsyncClient) -> ActorSession:
    suffix = secrets.token_hex(4)
    email = f"e2e.cust.{suffix}@gmail.com"
    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    password = "CustomerPass123!"

    signup_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "password": password,
            "first_name": "E2E",
            "last_name": "Customer",
            "phone": phone,
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text

    login_resp = await client.post(
        "/api/v1/auth/login/customer",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200, login_resp.text
    body = login_resp.json()
    token = body.get("accessToken") or body["access_token"]
    cust_id = UUID(body.get("customerId") or body["customer_id"])
    return ActorSession(
        actor_id=cust_id,
        user_id=UUID(body["user"]["id"]),
        email=email,
        phone=phone,
        headers=_bearer(token),
    )


async def _signup_and_login_provider(client: AsyncClient) -> ActorSession:
    suffix = secrets.token_hex(4)
    email = f"e2e.prov.{suffix}@gmail.com"
    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    password = "ProviderPass123!"

    signup_resp = await client.post(
        "/api/v1/auth/signup/provider",
        json={
            "email": email,
            "password": password,
            "first_name": "E2E",
            "last_name": "Provider",
            "phone": phone,
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text

    login_resp = await client.post(
        "/api/v1/auth/login/provider",
        json={"email": email, "password": password},
    )
    assert login_resp.status_code == 200, login_resp.text
    body = login_resp.json()
    token = body.get("accessToken") or body["access_token"]
    prov_id = UUID(body.get("providerId") or body["provider_id"])
    return ActorSession(
        actor_id=prov_id,
        user_id=UUID(body["user"]["id"]),
        email=email,
        phone=phone,
        headers=_bearer(token),
    )


async def _chapa_pay_and_verify_booking(
    client: AsyncClient,
    *,
    customer: ActorSession,
    booking_id: UUID,
    remaining_balance: bool = False,
    extra_payment: bool = False,
    tampered_client_amount: float | None = 1.0,
) -> dict[str, Any]:
    """Initialize live Chapa booking payment, pay checkout page with 0900123456, and verify."""
    init_payload: dict[str, Any] = {
        "purpose": "booking",
        "bookingId": str(booking_id),
        "email": customer.email,
        "firstName": "E2E",
        "lastName": "Customer",
        "phoneNumber": CHAPA_TEST_PHONE_NUMBER,
        "remainingBalance": remaining_balance,
        "extraPayment": extra_payment,
    }
    if tampered_client_amount is not None:
        init_payload["amount"] = tampered_client_amount

    init_resp = await _post_chapa_init(
        client,
        "/api/v1/payments/chapa/initialize",
        headers=customer.headers,
        json_body=init_payload,
    )
    assert init_resp.status_code == 200, init_resp.text
    init_data = init_resp.json()
    tx_ref = init_data["txRef"]
    await _complete_live_chapa_checkout(init_data["checkoutUrl"])

    verify_resp = await client.post(
        "/api/v1/payments/chapa/verify",
        headers=customer.headers,
        json={
            "txRef": tx_ref,
            "purpose": "booking",
            "bookingId": str(booking_id),
            "remainingBalance": remaining_balance,
            "extraPayment": extra_payment,
        },
    )
    assert verify_resp.status_code == 200, verify_resp.text
    return {"tx_ref": tx_ref, "init": init_data, "verify": verify_resp.json()}


async def _step1_onboarding_catalog_plan_activation_and_services(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_admin: Any,
) -> MarketplaceContext:
    """Create customer, provider, category/subcategory, tier plan, activation, and 4 approved services."""
    customer = await _signup_and_login_customer(client)
    provider = await _signup_and_login_provider(client)
    _, _, _, admin_token = await seed_admin()
    admin_headers = _bearer(admin_token)

    # Role guard: customer cannot create provider services
    forbidden_svc = await client.post(
        "/api/v1/providers/me/services",
        headers=customer.headers,
        json={
            "serviceName": "Forbidden",
            "categoryId": str(provider.actor_id),
            "subCategoryId": str(provider.actor_id),
            "price": 100,
        },
    )
    assert forbidden_svc.status_code == 403

    suffix = secrets.token_hex(3)
    cat_resp = await client.post(
        "/api/v1/admin/categories",
        headers=admin_headers,
        json={"categoryName": f"Home Repair {suffix}", "active": True, "description": "E2E category"},
    )
    assert cat_resp.status_code == 201, cat_resp.text
    category_id = UUID(cat_resp.json()["data"]["id"])

    subcat_resp = await client.post(
        "/api/v1/admin/subcategories",
        headers=admin_headers,
        json={"subCategoryName": f"Electrical {suffix}", "categoryId": str(category_id), "isFree": False},
    )
    assert subcat_resp.status_code == 201, subcat_resp.text
    subcategory_id = UUID(subcat_resp.json()["data"]["id"])

    # Unsubscribed provider cannot create services (service_tier_max == 0)
    blocked_svc = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json={
            "serviceName": "Blocked Before Plan",
            "categoryId": str(category_id),
            "subCategoryId": str(subcategory_id),
            "price": 500,
        },
    )
    assert blocked_svc.status_code == 422

    # Seed & subscribe to tier plan via live Chapa
    plan = Subscription(
        title=f"Pro Plan {suffix}",
        description="Up to 10 services",
        price=Decimal("500.00"),
        service_limit=10,
        duration="1 Month",
        plan_type="tier",
        active=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(plan)
    await db_session.flush()

    plans_resp = await client.get("/api/v1/payments/plans")
    assert plans_resp.status_code == 200
    assert any(p["id"] == plan.id for p in plans_resp.json())

    tier_init = await _post_chapa_init(
        client,
        "/api/v1/payments/service-tier/initiate",
        headers=provider.headers,
        json_body={"planId": plan.id, "tierMax": 10},
    )
    assert tier_init.status_code == 200, tier_init.text
    tier_tx_ref = tier_init.json()["txRef"]
    await _complete_live_chapa_checkout(tier_init.json()["checkoutUrl"])

    tier_verify = await client.post(
        "/api/v1/payments/service-tier/verify",
        headers=provider.headers,
        json={"txRef": tier_tx_ref, "providerId": str(provider.actor_id), "amount": 500.0, "tierMax": 10},
    )
    assert tier_verify.status_code == 200, tier_verify.text

    tier_row = (
        await db_session.execute(
            select(ServiceTierPayment)
            .where(ServiceTierPayment.provider_id == provider.actor_id)
            .order_by(ServiceTierPayment.created_at.desc())
        )
    ).scalars().first()
    assert tier_row is not None
    assert tier_row.payment_status == "success"

    # Create 4 service variants (normal, prepayment, custom-allowed, recurring)
    base_svc = {
        "categoryId": str(category_id),
        "subCategoryId": str(subcategory_id),
        "serviceLocationMode": "onsite",
        "serviceImage": [],
        "description": "E2E tested service",
    }
    r_norm = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json={**base_svc, "serviceName": f"Normal Service {suffix}", "type": "fixed", "price": 1000},
    )
    assert r_norm.status_code == 201, r_norm.text
    normal_service_id = UUID(r_norm.json()["id"])
    assert r_norm.json()["approved"] is False

    # Customer cannot book unapproved service when activation_paid=False & approved=False
    pre_book = await client.post(
        "/api/v1/customers/me/bookings",
        headers=customer.headers,
        json={
            "serviceId": str(normal_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa"},
        },
    )
    assert pre_book.status_code in (400, 404, 422)

    # Provider activation fee via live Chapa
    act_init = await _post_chapa_init(
        client,
        "/api/v1/payments/chapa/initialize",
        headers=provider.headers,
        json_body={
            "purpose": "activation",
            "amount": 200.0,
            "email": provider.email,
            "firstName": "E2E",
            "lastName": "Provider",
            "phoneNumber": CHAPA_TEST_PHONE_NUMBER,
        },
    )
    assert act_init.status_code == 200, act_init.text
    await _complete_live_chapa_checkout(act_init.json()["checkoutUrl"])

    act_verify = await client.post(
        "/api/v1/payments/provider-activation/verify",
        headers=provider.headers,
        json={"txRef": act_init.json()["txRef"], "providerId": str(provider.actor_id), "amount": 200.0},
    )
    assert act_verify.status_code == 200, act_verify.text

    # Customer cannot approve services; booking stays blocked until Admin approves
    assert (
        await client.post(f"/api/v1/admin/services/{normal_service_id}/approve", headers=customer.headers)
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/customers/me/bookings",
            headers=customer.headers,
            json={
                "serviceId": str(normal_service_id),
                "bookingDate": _future_booking_iso(),
                "bookingAddress": {"city": "Addis Ababa"},
            },
        )
    ).status_code in (400, 404, 422)

    r_pre = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json={
            **base_svc,
            "serviceName": f"Prepayment Service {suffix}",
            "type": "fixed",
            "price": 2000,
            "prePayment": True,
            "prePaymentPercent": 30,
        },
    )
    assert r_pre.status_code == 201, r_pre.text
    prepayment_service_id = UUID(r_pre.json()["id"])

    r_custom = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json={
            **base_svc,
            "serviceName": f"Custom Offer Service {suffix}",
            "type": "flexible",
            "price": 1500,
            "allows_custom_offer": True,
        },
    )
    assert r_custom.status_code == 201, r_custom.text
    custom_service_id = UUID(r_custom.json()["id"])

    r_rec = await client.post(
        "/api/v1/providers/me/services",
        headers=provider.headers,
        json={
            **base_svc,
            "serviceName": f"Recurring Service {suffix}",
            "type": "fixed",
            "price": 800,
            "pricing_type": "RECURRING",
            "billing_interval": "month",
            "billing_interval_count": 1,
        },
    )
    assert r_rec.status_code == 201, r_rec.text
    recurring_service_id = UUID(r_rec.json()["id"])

    # Admin approves all created services
    for sid in (normal_service_id, prepayment_service_id, custom_service_id, recurring_service_id):
        app_resp = await client.post(f"/api/v1/admin/services/{sid}/approve", headers=admin_headers)
        assert app_resp.status_code == 200, app_resp.text

    prov_row = (await db_session.execute(select(Provider).where(Provider.id == provider.actor_id))).scalar_one()
    svc_row = (await db_session.execute(select(Service).where(Service.id == normal_service_id))).scalar_one()
    assert prov_row.service_tier_max == 10
    assert prov_row.activation_paid is True
    assert svc_row.approved is True

    return MarketplaceContext(
        customer=customer,
        provider=provider,
        admin_headers=admin_headers,
        category_id=category_id,
        subcategory_id=subcategory_id,
        plan_id=plan.id,
        normal_service_id=normal_service_id,
        prepayment_service_id=prepayment_service_id,
        custom_service_id=custom_service_id,
        recurring_service_id=recurring_service_id,
    )


async def _step2_normal_service_live_chapa_and_webhook(
    client: AsyncClient,
    db_session: AsyncSession,
    env: MarketplaceContext,
) -> None:
    """Normal service: tampered client amount ignored, live checkout + verify, webhook idempotency, underpay 409."""
    b_resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.normal_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa", "street": "Bole"},
            "quantity": 2,
            "paymentType": "chapa",
        },
    )
    assert b_resp.status_code == 201, b_resp.text
    booking_id = UUID(b_resp.json()["id"])

    assert (
        await client.post(
            "/api/v1/payments/chapa/initialize",
            json={"purpose": "booking", "bookingId": str(booking_id)},
        )
    ).status_code == 401

    init_resp = await _post_chapa_init(
        client,
        "/api/v1/payments/chapa/initialize",
        headers=env.customer.headers,
        json_body={
            "purpose": "booking",
            "bookingId": str(booking_id),
            "amount": 1.0,
            "email": env.customer.email,
            "phoneNumber": CHAPA_TEST_PHONE_NUMBER,
        },
    )
    assert init_resp.status_code == 200, init_resp.text
    tx_ref = init_resp.json()["txRef"]

    pending_pay = (await db_session.execute(select(Payment).where(Payment.provider_ref == tx_ref))).scalar_one()
    assert pending_pay.status == "pending_payment"
    assert Decimal(str(pending_pay.amount)) == Decimal("2000.00")

    # Underpayment guard using a real 500 ETB Chapa transaction against a 2000 ETB booking
    under_init = await _post_chapa_init(
        client,
        "/api/v1/payments/chapa/initialize",
        headers=env.customer.headers,
        json_body={
            "purpose": "wallet",
            "amount": 500.0,
            "email": env.customer.email,
            "phoneNumber": CHAPA_TEST_PHONE_NUMBER,
        },
    )
    assert under_init.status_code == 200, under_init.text
    await _complete_live_chapa_checkout(under_init.json()["checkoutUrl"])
    bad_verify = await client.post(
        "/api/v1/payments/chapa/verify",
        headers=env.customer.headers,
        json={"txRef": under_init.json()["txRef"], "purpose": "booking", "bookingId": str(booking_id)},
    )
    assert bad_verify.status_code == 409

    # Complete full 2000 ETB checkout on Chapa & verify
    await _complete_live_chapa_checkout(init_resp.json()["checkoutUrl"])
    ok_verify = await client.post(
        "/api/v1/payments/chapa/verify",
        headers=env.customer.headers,
        json={"txRef": tx_ref, "purpose": "booking", "bookingId": str(booking_id)},
    )
    assert ok_verify.status_code == 200, ok_verify.text
    assert Decimal(str(ok_verify.json()["amount"])) == Decimal("2000.00")

    raw, wh_headers = _sign_chapa_webhook({"tx_ref": tx_ref, "status": "success"})
    wh_resp = await client.post("/api/v1/payments/chapa/webhook", content=raw, headers=wh_headers)
    assert wh_resp.status_code == 200, wh_resp.text
    assert wh_resp.json()["created"] is False

    pays = (await db_session.execute(select(Payment).where(Payment.booking_id == booking_id))).scalars().all()
    assert len(pays) == 1
    assert pays[0].status == "payment_completed"

    bk = (await db_session.execute(select(BookedService).where(BookedService.id == booking_id))).scalar_one()
    assert bk.payment_completed is True
    assert bk.payment_status == "payment_completed"


async def _step3_telebirr_and_wallet_flows(
    client: AsyncClient,
    db_session: AsyncSession,
    env: MarketplaceContext,
    tb_orders: dict[str, Decimal],
) -> None:
    """Normal service via Telebirr (init -> notify -> verify) and Wallet (live Chapa top-up -> pay-wallet)."""
    tb_book_resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.normal_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa"},
            "paymentType": "telebirr",
        },
    )
    assert tb_book_resp.status_code == 201, tb_book_resp.text
    tb_booking_id = UUID(tb_book_resp.json()["id"])

    tb_init = await client.post(
        "/api/v1/payments/telebirr/initialize",
        headers=env.customer.headers,
        json={
            "purpose": "booking",
            "bookingId": str(tb_booking_id),
            "amount": 5.0,
            "returnUrl": "https://web.example.test/pay/done",
        },
    )
    assert tb_init.status_code == 200, tb_init.text
    merch_order_id = tb_init.json()["txRef"]
    assert tb_orders[merch_order_id] == Decimal("1000.00")

    tb_notify = await client.post(
        "/api/v1/payments/telebirr/notify",
        json={"merch_order_id": merch_order_id, "trade_status": "PAY_SUCCESS", "total_amount": "1000.00"},
    )
    assert tb_notify.status_code == 200, tb_notify.text
    assert tb_notify.json()["success"] is True

    tb_verify = await client.post(
        "/api/v1/payments/telebirr/verify",
        headers=env.customer.headers,
        json={"txRef": merch_order_id, "purpose": "booking", "bookingId": str(tb_booking_id)},
    )
    assert tb_verify.status_code == 200, tb_verify.text
    assert tb_verify.json()["created"] is False

    tb_pay = (await db_session.execute(select(Payment).where(Payment.booking_id == tb_booking_id))).scalar_one()
    assert tb_pay.status == "payment_completed"
    assert tb_pay.provider == "telebirr"

    # Wallet flow
    w_book_resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.normal_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa"},
            "paymentType": "wallet",
        },
    )
    assert w_book_resp.status_code == 201
    w_booking_id = UUID(w_book_resp.json()["id"])

    insuff = await client.post(
        f"/api/v1/customers/me/bookings/{w_booking_id}/pay-wallet",
        headers=env.customer.headers,
        json={},
    )
    assert insuff.status_code in (400, 402, 409, 422)

    topup_init = await _post_chapa_init(
        client,
        "/api/v1/payments/chapa/initialize",
        headers=env.customer.headers,
        json_body={
            "purpose": "wallet",
            "amount": 1500.0,
            "email": env.customer.email,
            "phoneNumber": CHAPA_TEST_PHONE_NUMBER,
        },
    )
    assert topup_init.status_code == 200, topup_init.text
    await _complete_live_chapa_checkout(topup_init.json()["checkoutUrl"])

    topup_resp = await client.post(
        "/api/v1/payments/chapa/verify",
        headers=env.customer.headers,
        json={"txRef": topup_init.json()["txRef"], "purpose": "wallet"},
    )
    assert topup_resp.status_code == 200, topup_resp.text

    wallet_pay = await client.post(
        f"/api/v1/customers/me/bookings/{w_booking_id}/pay-wallet",
        headers=env.customer.headers,
        json={},
    )
    assert wallet_pay.status_code == 200, wallet_pay.text

    cust_row = (await db_session.execute(select(Customer).where(Customer.id == env.customer.actor_id))).scalar_one()
    assert Decimal(str(cust_row.wallet_amount or 0)) == Decimal("500.00")

    w_pay_row = (await db_session.execute(select(Payment).where(Payment.booking_id == w_booking_id))).scalar_one()
    assert w_pay_row.status == "payment_completed"
    assert w_pay_row.payment_method == "wallet"


async def _step4_prepayment_split_flow(
    client: AsyncClient,
    db_session: AsyncSession,
    env: MarketplaceContext,
) -> None:
    """Prepayment service: 30% deposit (600) + remaining balance (1400) via live Chapa."""
    b_resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.prepayment_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa"},
            "paymentType": "chapa",
        },
    )
    assert b_resp.status_code == 201, b_resp.text
    booking_id = UUID(b_resp.json()["id"])
    assert Decimal(str(b_resp.json()["totalAmount"])) == Decimal("600.00")

    leg1 = await _chapa_pay_and_verify_booking(
        client,
        customer=env.customer,
        booking_id=booking_id,
        remaining_balance=False,
    )
    assert Decimal(str(leg1["verify"]["amount"])) == Decimal("600.00")

    assert (
        await client.post(
            "/api/v1/payments/chapa/initialize",
            headers=env.customer.headers,
            json={"purpose": "booking", "bookingId": str(booking_id), "remainingBalance": False},
        )
    ).status_code == 409

    leg2 = await _chapa_pay_and_verify_booking(
        client,
        customer=env.customer,
        booking_id=booking_id,
        remaining_balance=True,
    )
    assert Decimal(str(leg2["verify"]["amount"])) == Decimal("1400.00")

    assert (
        await client.post(
            "/api/v1/payments/chapa/initialize",
            headers=env.customer.headers,
            json={"purpose": "booking", "bookingId": str(booking_id), "remainingBalance": True},
        )
    ).status_code == 409

    pays = (
        await db_session.execute(
            select(Payment).where(Payment.booking_id == booking_id).order_by(Payment.created_at)
        )
    ).scalars().all()
    assert len(pays) == 2
    assert [Decimal(str(p.amount)) for p in pays] == [Decimal("600.00"), Decimal("1400.00")]

    bk = (await db_session.execute(select(BookedService).where(BookedService.id == booking_id))).scalar_one()
    assert Decimal(str(bk.total_amount)) == Decimal("2000.00")
    assert bk.payment_completed is True


async def _step5_custom_offer_flow(
    client: AsyncClient,
    db_session: AsyncSession,
    env: MarketplaceContext,
) -> None:
    """Custom-offer service: offer (1250) -> provider accept -> live Chapa pay & verify."""
    offer_resp = await client.post(
        "/api/v1/customers/me/offers",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.custom_service_id),
            "providerId": str(env.provider.actor_id),
            "offeredPrice": 1250.0,
            "message": "Custom kitchen wiring request",
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa", "street": "Kazanchis"},
            "serviceDescription": "Wire 4 sockets",
        },
    )
    assert offer_resp.status_code == 201, offer_resp.text
    offer_id = UUID(offer_resp.json()["id"])

    accept_resp = await client.post(
        f"/api/v1/providers/me/offers/{offer_id}/accept", headers=env.provider.headers
    )
    assert accept_resp.status_code == 200, accept_resp.text
    booking_id = UUID(accept_resp.json()["bookingId"])

    res = await _chapa_pay_and_verify_booking(client, customer=env.customer, booking_id=booking_id)
    assert Decimal(str(res["verify"]["amount"])) == Decimal("1250.00")

    pay = (await db_session.execute(select(Payment).where(Payment.booking_id == booking_id))).scalar_one()
    assert Decimal(str(pay.amount)) == Decimal("1250.00")
    assert pay.status == "payment_completed"


async def _step6_recurring_coupon_tax_extra_payout_and_refund_flow(
    client: AsyncClient,
    db_session: AsyncSession,
    env: MarketplaceContext,
) -> None:
    """Recurring period + 10% coupon + 15% tax + extra payment + provider payout + refund (payment_cancelled)."""
    coupon = Coupon(
        created_at=datetime.now(timezone.utc),
        active=True,
        amount=Decimal("10"),
        code="E2ETEN",
        is_fix=False,
        is_private=False,
        title="10% off",
        min_amount=Decimal("100"),
    )
    tax = CountryTax(
        created_at=datetime.now(timezone.utc),
        active=True,
        country="Ethiopia",
        is_fix=False,
        name="VAT",
        value=Decimal("15"),
        type="percentage",
    )
    db_session.add_all([coupon, tax])
    await db_session.flush()

    rec_resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.recurring_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa", "country": "Ethiopia"},
            "coupon": "E2ETEN",
            "paymentType": "chapa",
        },
    )
    assert rec_resp.status_code == 201, rec_resp.text
    rec_id = UUID(rec_resp.json()["id"])

    rec_bk = (await db_session.execute(select(BookedService).where(BookedService.id == rec_id))).scalar_one()
    assert rec_bk.current_period_start is not None
    assert rec_bk.current_period_end is not None
    assert Decimal(str(rec_bk.total_amount)) == Decimal("828.00")

    rec_pay = await _chapa_pay_and_verify_booking(client, customer=env.customer, booking_id=rec_id)
    assert Decimal(str(rec_pay["verify"]["amount"])) == Decimal("828.00")

    # Cross-customer ownership guard
    other_cust = await _signup_and_login_customer(client)
    assert (
        await client.post(
            "/api/v1/payments/chapa/initialize",
            headers=other_cust.headers,
            json={"purpose": "booking", "bookingId": str(rec_id)},
        )
    ).status_code == 404

    # Extra payment (250) + completion payout
    assert (
        await client.post(f"/api/v1/providers/me/bookings/{rec_id}/accept", headers=env.provider.headers)
    ).status_code == 200
    rec_bk.extra_charge_amount = "250.00"
    await db_session.flush()

    extra_pay = await _chapa_pay_and_verify_booking(
        client,
        customer=env.customer,
        booking_id=rec_id,
        extra_payment=True,
    )
    assert Decimal(str(extra_pay["verify"]["amount"])) == Decimal("250.00")

    complete_resp = await client.post(f"/api/v1/payments/bookings/{rec_id}/complete", headers=env.provider.headers)
    assert complete_resp.status_code == 200, complete_resp.text

    prov_row = (await db_session.execute(select(Provider).where(Provider.id == env.provider.actor_id))).scalar_one()
    assert Decimal(str(prov_row.wallet_amount or 0)) > Decimal("0.00")

    # Refund flow
    ref_book_resp = await client.post(
        "/api/v1/customers/me/bookings",
        headers=env.customer.headers,
        json={
            "serviceId": str(env.normal_service_id),
            "bookingDate": _future_booking_iso(),
            "bookingAddress": {"city": "Addis Ababa"},
            "paymentType": "chapa",
        },
    )
    assert ref_book_resp.status_code == 201
    ref_booking_id = UUID(ref_book_resp.json()["id"])

    await _chapa_pay_and_verify_booking(client, customer=env.customer, booking_id=ref_booking_id)

    refund_resp = await client.post(
        f"/api/v1/payments/bookings/{ref_booking_id}/refund",
        headers=env.customer.headers,
    )
    assert refund_resp.status_code == 200, refund_resp.text

    refunded_pay = (await db_session.execute(select(Payment).where(Payment.booking_id == ref_booking_id))).scalar_one()
    assert refunded_pay.status == "payment_cancelled"

    ref_bk = (await db_session.execute(select(BookedService).where(BookedService.id == ref_booking_id))).scalar_one()
    assert ref_bk.payment_status == "payment_cancelled"

    expected_refund = Decimal(str(ref_bk.total_amount))
    cust_row = (await db_session.execute(select(Customer).where(Customer.id == env.customer.actor_id))).scalar_one()
    assert Decimal(str(cust_row.wallet_amount or 0)) >= expected_refund

    refund_txs = (
        await db_session.execute(
            select(WalletTransaction).where(WalletTransaction.transaction_id == str(ref_booking_id))
        )
    ).scalars().all()
    assert any(tx.is_credit is True and Decimal(str(tx.amount)) == expected_refund for tx in refund_txs)


@pytest.mark.skipif(
    not (settings.CHAPA_SECRET_KEY or "").strip(),
    reason="Requires live CHAPA_SECRET_KEY in environment",
)
@pytest.mark.asyncio
async def test_e2e_full_marketplace_booking_and_payment_flow(
    client: AsyncClient,
    db_session: AsyncSession,
    seed_admin: Any,
    monkeypatch: pytest.MonkeyPatch,
):
    """Run the entire onboarding -> catalog -> plan -> activation -> services -> approval -> booking & payment flow against live Chapa."""
    tb_orders = _install_telebirr_mock(monkeypatch)
    env = await _step1_onboarding_catalog_plan_activation_and_services(client, db_session, seed_admin)
    await _step2_normal_service_live_chapa_and_webhook(client, db_session, env)
    await _step3_telebirr_and_wallet_flows(client, db_session, env, tb_orders)
    await _step4_prepayment_split_flow(client, db_session, env)
    await _step5_custom_offer_flow(client, db_session, env)
    await _step6_recurring_coupon_tax_extra_payout_and_refund_flow(client, db_session, env)
