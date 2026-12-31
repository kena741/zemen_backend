"""Chapa checkout: fee, return page, webhook signatures and confirm-by-ref."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.config import EnvironmentOptions, settings
from app.core.services import chapa_client
from app.core.services.chapa_client import ChapaInitializeResult, ChapaVerifyResult
from app.persistence.sqlalchemy.models.config import CountryTax
from app.persistence.sqlalchemy.models.finance import Payment, WalletTransaction

SECRET = "whsec_flow_test"
API = "/api/v1/payments/chapa"


@pytest.fixture
def chapa(monkeypatch):
    """Stand-in Chapa: records initialize calls; `paid[tx_ref]` is what it collected."""

    class Stub:
        sent: dict = {}
        paid: dict = {}
        currency = "ETB"

    stub = Stub()
    stub.sent, stub.paid = {}, {}

    async def initialize(**kwargs):
        stub.sent = kwargs
        return ChapaInitializeResult(
            tx_ref=kwargs["tx_ref"], checkout_url="https://checkout.chapa.co/x",
            status="success", message="Hosted Link",
        )

    async def verify(tx_ref, http=None):
        if tx_ref not in stub.paid:
            raise HTTPException(status_code=409, detail="Payment not successful")
        return ChapaVerifyResult(
            tx_ref=tx_ref, amount=Decimal(stub.paid[tx_ref]),
            currency=stub.currency, raw_status="success",
        )

    monkeypatch.setattr(chapa_client, "initialize_transaction", initialize)
    monkeypatch.setattr(chapa_client, "verify_tx_ref", verify)
    monkeypatch.setattr(settings, "CHAPA_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(settings, "CHAPA_CALLBACK_URL", None)
    monkeypatch.setattr(settings, "API_PUBLIC_URL", "test")  # must not be used
    return stub


@pytest.fixture
async def chapa_fee(db_session):
    db_session.add(
        CountryTax(
            id=990001, created_at=datetime.now(UTC), active=True, country="Ethiopia",
            name="Chapa fee", value=Decimal("3.5"), is_fix=False,
        )
    )
    await db_session.flush()


async def _start_booking(client, db_session, seed_provider, seed_booking, total="200.00"):
    ac, customer = client
    provider, *_ = await seed_provider()
    booking = await seed_booking(
        provider_id=provider.id, customer_id=customer.id, status="accepted"
    )
    booking.total_amount = Decimal(total)
    booking.payment_completed = False
    await db_session.flush()
    res = await ac.post(
        f"{API}/initialize",
        json={"bookingId": str(booking.id), "amount": 1},
        headers={"host": "api.test", "x-forwarded-proto": "https"},
    )
    assert res.status_code == 200, res.text
    return booking, res.json()


async def _payment(db_session, ref) -> Payment:
    return (
        await db_session.execute(select(Payment).where(Payment.provider_ref == ref))
    ).scalar_one()


async def test_booking_charges_fee_but_records_booking_amount(
    customer_client, db_session, seed_provider, seed_booking, chapa, chapa_fee
):
    booking, body = await _start_booking(customer_client, db_session, seed_provider, seed_booking)
    ref = body["txRef"]
    assert (body["baseAmount"], body["feeAmount"], body["amount"]) == (200.0, 7.0, 207.0)
    assert chapa.sent["amount"] == Decimal("207.00")
    assert chapa.sent["callback_url"] == f"https://api.test{API}/webhook"
    assert chapa.sent["return_url"] == f"https://api.test{API}/return?tx_ref={ref}"
    assert len(chapa.sent["customization"]["title"]) <= 16
    assert chapa.sent["meta"]["booking_id"] == str(booking.id)

    chapa.paid[ref] = "207.00"
    page = await customer_client[0].get(f"{API}/return", params={"tx_ref": ref})
    assert page.status_code == 200
    assert "Payment received" in page.text
    assert f"zemenservice://payment?tx_ref={ref}" in page.text

    pay = await _payment(db_session, ref)
    assert (pay.status, pay.amount) == ("payment_completed", Decimal("200.00"))
    await db_session.refresh(booking)
    assert booking.payment_completed is True
    assert booking.total_amount == Decimal("200.00")


async def test_no_fee_row_means_no_fee(
    customer_client, db_session, seed_provider, seed_booking, chapa
):
    _, body = await _start_booking(customer_client, db_session, seed_provider, seed_booking)
    assert (body["amount"], body["feeAmount"]) == (200.0, 0.0)


async def test_wallet_topup_credits_once_across_all_confirm_routes(
    customer_client, db_session, chapa, chapa_fee
):
    ac, customer = customer_client
    before = Decimal(customer.wallet_amount or 0)
    res = await ac.post(f"{API}/initialize", json={"purpose": "wallet", "amount": 100})
    assert res.status_code == 200, res.text
    ref = res.json()["txRef"]
    assert res.json()["amount"] == 103.5

    early = await ac.post(f"{API}/confirm-by-ref", json={"txRef": ref})
    assert early.status_code == 409

    chapa.paid[ref] = "103.50"
    raw = json.dumps({"event": "charge.success", "data": {"tx_ref": ref, "status": "success"}})
    sig = hmac.new(SECRET.encode(), SECRET.encode(), hashlib.sha256).hexdigest()
    hook = await ac.post(
        f"{API}/webhook", content=raw,
        headers={"chapa-signature": sig, "content-type": "application/json"},
    )
    assert hook.status_code == 200, hook.text
    assert hook.json()["created"] is True
    for again in (
        await ac.post(f"{API}/confirm-by-ref", json={"txRef": ref}),
        await ac.post(f"{API}/verify", json={"txRef": ref, "purpose": "wallet"}),
    ):
        assert again.status_code == 200, again.text
        assert again.json()["created"] is False
    assert "Payment received" in (await ac.get(f"{API}/return", params={"tx_ref": ref})).text

    await db_session.refresh(customer)
    assert Decimal(customer.wallet_amount) - before == Decimal("100.00")
    rows = (
        await db_session.execute(
            select(WalletTransaction).where(WalletTransaction.transaction_id == ref)
        )
    ).scalars().all()
    assert len(rows) == 1


@pytest.mark.parametrize(
    ("collected", "currency"), [(None, "ETB"), ("5.00", "ETB"), ("200.00", "USD")]
)
async def test_return_page_never_credits_a_bad_payment(
    customer_client, db_session, seed_provider, seed_booking, chapa, collected, currency
):
    booking, body = await _start_booking(customer_client, db_session, seed_provider, seed_booking)
    ref = body["txRef"]
    chapa.currency = currency
    if collected:
        chapa.paid[ref] = collected
    page = await customer_client[0].get(f"{API}/return", params={"tx_ref": ref})
    assert page.status_code == 200
    assert "Checking your payment" in page.text
    assert (await _payment(db_session, ref)).status == "pending_payment"
    await db_session.refresh(booking)
    assert booking.payment_completed is not True


async def test_return_page_escapes_the_reference(customer_client, chapa):
    page = await customer_client[0].get(
        f"{API}/return", params={"tx_ref": '"><script>alert(1)</script>'}
    )
    assert page.status_code == 200
    assert "alert(1)" not in page.text


async def test_confirm_by_ref_is_owner_only(customer_client, db_session, chapa):
    ac, customer = customer_client
    res = await ac.post(f"{API}/initialize", json={"purpose": "wallet", "amount": 50})
    ref = res.json()["txRef"]
    chapa.paid[ref] = "50"
    from app.core.services.payment_service import ChapaConfirmService

    class Other:
        customer_id = None

    with pytest.raises(HTTPException) as err:
        await ChapaConfirmService(db_session).confirm(ref, ctx=Other())
    assert err.value.status_code == 404
    assert (await _payment(db_session, ref)).status == "pending_payment"


async def test_reused_reference_is_refused(customer_client, chapa):
    ac, _ = customer_client
    body = {"purpose": "wallet", "amount": 50, "txRef": "wallet_reused_1"}
    assert (await ac.post(f"{API}/initialize", json=body)).status_code == 200
    assert (await ac.post(f"{API}/initialize", json=body)).status_code == 409


async def test_webhook_signatures(customer_client, chapa, monkeypatch):
    ac, _ = customer_client
    payload = {"tx_ref": "unknown-ref-1", "status": "success", "name": "አበበ"}
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode()
    compact = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()

    def sign(data: bytes) -> str:
        return hmac.new(SECRET.encode(), data, hashlib.sha256).hexdigest()

    async def post(**headers):
        res = await ac.post(
            f"{API}/webhook", content=raw,
            headers={"content-type": "application/json", **headers},
        )
        return res.status_code

    assert await post(**{"x-chapa-signature": sign(raw)}) == 200
    assert await post(**{"x-chapa-signature": sign(compact)}) == 200
    assert await post(**{"chapa-signature": sign(SECRET.encode())}) == 200
    assert await post(**{"x-chapa-signature": "bad"}) == 401
    assert await post(**{"x-chapa-signature": SECRET}) == 401
    assert await post() == 401

    monkeypatch.setattr(settings, "CHAPA_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "CHAPA_SECRET_KEY", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", EnvironmentOptions.STAGING)
    assert await post() == 401


async def test_chapa_fee_is_not_a_booking_tax(db_session, chapa_fee):
    from app.core.services.customer.booking_pricing import calculate_taxes
    from app.persistence.repositories.tax_repo import CountryTaxRepository

    taxes, total = await calculate_taxes(
        Decimal("200.00"), CountryTaxRepository(db_session), "Ethiopia"
    )
    assert total == Decimal("0.00")
    assert taxes == []


async def test_rejected_email_is_dropped_not_fatal():
    sent = []

    class Http:
        async def post(self, url, headers, json):
            sent.append(json)
            if "email" in json:
                return 400, {"message": {"email": ["must be a valid email address."]}}
            return 200, {"status": "success", "data": {"checkout_url": "https://c.test"}}

    res = await chapa_client.initialize_transaction(
        amount="10", tx_ref="probe-email-1", email="customer@example.com", http=Http()
    )
    assert res.checkout_url == "https://c.test"
    assert ["email" in body for body in sent] == [True, False]


async def test_verify_featured_request_payment_marks_service_featured(
    provider_client,
    db_session,
    seed_service,
    chapa,
):
    ac, prov = provider_client
    svc = await seed_service(provider_id=prov.id, service_name="Featured Candidate", approved=True)
    chapa.paid["chapa-feat-001"] = "250.00"

    resp = await ac.post(
        "/api/v1/payments/featured-request/verify",
        json={
            "txRef": "chapa-feat-001",
            "providerId": str(prov.id),
            "serviceId": str(svc.id),
            "amount": 250.0,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "success"
    assert body["feature"] is True

    await db_session.refresh(svc)
    assert svc.feature is True
    assert svc.feature_requested_status == "accepted"
    assert svc.feature_requested_at is not None
