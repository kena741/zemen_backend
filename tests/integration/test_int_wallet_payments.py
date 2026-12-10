"""Integration tests for Wallet and Payments endpoints.

Covers:
  - Wallet:
    - GET    /api/v1/wallet/balance
    - GET    /api/v1/wallet/transactions
    - GET    /api/v1/wallet/withdrawals
    - POST   /api/v1/wallet/withdrawals
    - GET    /api/v1/wallet/payment-methods
    - POST   /api/v1/wallet/payment-methods
    - DELETE /api/v1/wallet/payment-methods/{id}
  - Payments:
    - GET    /api/v1/payments/settings
    - GET    /api/v1/payments/taxes
    - GET    /api/v1/payments/status
    - GET    /api/v1/payments/chapa/banks
    - POST   /api/v1/payments/chapa/verify
"""

from __future__ import annotations

import uuid
import pytest
from httpx import AsyncClient


# ===========================================================================
# Wallet Endpoints
# ===========================================================================


@pytest.mark.asyncio
async def test_wallet_balance_unauthenticated_401(client: AsyncClient):
    """GET /api/v1/wallet/balance without auth returns 401."""
    resp = await client.get("/api/v1/wallet/balance")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_wallet_balance_customer_200(customer_client):
    """GET /api/v1/wallet/balance returns user wallet balance and ETB currency."""
    client, cust = customer_client
    resp = await client.get("/api/v1/wallet/balance")
    assert resp.status_code == 200
    data = resp.json()
    assert "balance" in data
    assert data["currency"] == "ETB"


@pytest.mark.asyncio
async def test_wallet_transactions_empty_200(customer_client):
    """GET /api/v1/wallet/transactions returns paginated ledger transactions."""
    client, cust = customer_client
    resp = await client.get("/api/v1/wallet/transactions")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert isinstance(data["items"], list)


@pytest.mark.asyncio
async def test_wallet_withdrawals_unauthenticated_401(client: AsyncClient):
    """GET /api/v1/wallet/withdrawals without auth returns 401."""
    resp = await client.get("/api/v1/wallet/withdrawals")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_wallet_withdrawals_provider_200(provider_client):
    """GET /api/v1/wallet/withdrawals returns provider withdrawal requests."""
    client, prov = provider_client
    resp = await client.get("/api/v1/wallet/withdrawals")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert isinstance(data["items"], list)


@pytest.mark.asyncio
async def test_wallet_withdrawals_not_blocked_by_legacy_503(provider_client):
    """POST /api/v1/wallet/withdrawals processes request without legacy 503 gating."""
    client, prov = provider_client
    payload = {
        "amount": 500.0,
        "note": "Weekly payout request",
    }
    resp = await client.post("/api/v1/wallet/withdrawals", json=payload)
    assert resp.status_code != 503


@pytest.mark.asyncio
async def test_provider_payment_methods_lifecycle(provider_client):
    """Provider registers a bank account, lists payout methods, and deletes it."""
    client, prov = provider_client

    # 1. Create payout method
    create_payload = {
        "bankName": "Commercial Bank of Ethiopia",
        "accountNumber": "1000123456789",
        "holderName": "Provider Test Account",
    }
    resp = await client.post("/api/v1/wallet/payment-methods", json=create_payload)
    assert resp.status_code == 201
    method_data = resp.json()
    method_id = method_data["id"]
    assert method_data["bankName"] == "Commercial Bank of Ethiopia"
    assert method_data["accountNumber"] == "1000123456789"

    # 2. List methods
    resp = await client.get("/api/v1/wallet/payment-methods")
    assert resp.status_code == 200
    items = resp.json()
    assert any(m["id"] == method_id for m in items)

    # 3. Delete payout method
    resp = await client.delete(f"/api/v1/wallet/payment-methods/{method_id}")
    assert resp.status_code == 204


# ===========================================================================
# Payments Endpoints
# ===========================================================================


@pytest.mark.asyncio
async def test_payments_settings_public_200(client: AsyncClient):
    """GET /api/v1/payments/settings returns public payment config."""
    resp = await client.get("/api/v1/payments/settings")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_payments_taxes_public_200(client: AsyncClient):
    """GET /api/v1/payments/taxes returns platform country taxes list."""
    resp = await client.get("/api/v1/payments/taxes")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_payments_status_public_200(client: AsyncClient):
    """GET /api/v1/payments/status returns migration phase status."""
    resp = await client.get("/api/v1/payments/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "enabled" in data
    assert "phase" in data


@pytest.mark.asyncio
async def test_payments_chapa_banks_public_200(client: AsyncClient):
    """GET /api/v1/payments/chapa/banks returns list of supported Ethiopian banks."""
    resp = await client.get("/api/v1/payments/chapa/banks")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)


@pytest.mark.asyncio
async def test_payments_chapa_verify_unauthenticated_401(client: AsyncClient):
    """POST /api/v1/payments/chapa/verify without auth returns 401."""
    resp = await client.post("/api/v1/payments/chapa/verify", json={"txRef": "test-tx-12345"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_payments_chapa_verify_authenticated_not_blocked(customer_client):
    """POST /api/v1/payments/chapa/verify executes transaction verification without legacy 503 gating."""
    cust_ac, _ = customer_client
    resp = await cust_ac.post(
        "/api/v1/payments/chapa/verify",
        json={"txRef": "test-tx-12345", "purpose": "gateway"},
    )
    assert resp.status_code != 503


@pytest.mark.asyncio
async def test_payments_chapa_verify_booking_records_payment(
    customer_client,
    db_session,
    seed_provider,
    seed_booking,
    monkeypatch,
):
    """POST /api/v1/payments/chapa/verify with purpose='booking' records Payment and marks booking paid."""
    from decimal import Decimal
    from sqlalchemy import select
    from app.core.services import chapa_client as chapa_mod
    from app.core.services.chapa_client import ChapaVerifyResult
    from app.persistence.sqlalchemy.models.booking import BookedService
    from app.persistence.sqlalchemy.models.finance import Payment

    cust_ac, cust = customer_client
    prov, _, _, _ = await seed_provider()
    bk = await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="accepted",
    )
    bk.total_amount = Decimal("450.00")
    bk.sub_total = Decimal("450.00")
    await db_session.flush()

    async def fake_verify(tx_ref: str, http=None):
        return ChapaVerifyResult(
            tx_ref=tx_ref,
            amount=Decimal("450.00"),
            currency="ETB",
            raw_status="success",
        )

    monkeypatch.setattr(chapa_mod, "verify_tx_ref", fake_verify)

    resp = await cust_ac.post(
        "/api/v1/payments/chapa/verify",
        json={
            "txRef": f"tx-chapa-{bk.id.hex[:8]}",
            "purpose": "booking",
            "bookingId": str(bk.id),
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "success"
    assert data["booking_id"] == str(bk.id)
    assert data["created"] is True

    pay = (
        await db_session.execute(select(Payment).where(Payment.booking_id == bk.id))
    ).scalar_one()
    assert float(pay.amount) == 450.0
    assert pay.status == "payment_completed"
    assert pay.payment_method == "chapa"
    assert pay.provider == "chapa"

    refreshed_bk = (
        await db_session.execute(select(BookedService).where(BookedService.id == bk.id))
    ).scalar_one()
    assert refreshed_bk.payment_completed is True
    assert refreshed_bk.payment_status == "payment_completed"


@pytest.mark.asyncio
async def test_chapa_initialize_and_webhook_prepayment_then_remaining_balance(
    customer_client,
    db_session,
    seed_provider,
    seed_booking,
    monkeypatch,
):
    """Chapa init creates pending_payment; webhook fulfills deposit and remaining balance."""
    import hashlib
    import hmac
    import json
    from decimal import Decimal
    from sqlalchemy import select
    from app.config import settings
    from app.core.services import chapa_client as chapa_mod
    from app.core.services.chapa_client import ChapaInitializeResult, ChapaVerifyResult
    from app.persistence.sqlalchemy.models.booking import BookedService
    from app.persistence.sqlalchemy.models.finance import Payment

    monkeypatch.setattr(settings, "CHAPA_WEBHOOK_SECRET", "whsec_int_test")
    cust_ac, cust = customer_client
    prov, _, _, _ = await seed_provider()
    bk = await seed_booking(provider_id=prov.id, customer_id=cust.id, status="accepted")
    bk.total_amount = Decimal("300.00")
    bk.sub_total = Decimal("1000.00")
    bk.service_details = {"fullTotalAmount": 1000.0, "prePayment": True, "prePaymentAmount": 300.0}
    await db_session.flush()

    async def fake_init(**kwargs):
        return ChapaInitializeResult(
            tx_ref=kwargs["tx_ref"],
            checkout_url=f"https://checkout.chapa.co/{kwargs['tx_ref']}",
            status="success",
            message="Hosted Link",
        )

    monkeypatch.setattr(chapa_mod, "initialize_transaction", fake_init)

    # 1. Initialize deposit checkout (tampered client amount ignored -> 300.00 pending_payment)
    init_dep = await cust_ac.post(
        "/api/v1/payments/chapa/initialize",
        json={"bookingId": str(bk.id), "purpose": "booking", "amount": 1.0},
    )
    assert init_dep.status_code == 200, init_dep.text
    dep_ref = init_dep.json()["txRef"]
    assert "-init-" in dep_ref

    dep_pay = (
        await db_session.execute(select(Payment).where(Payment.provider_ref == dep_ref))
    ).scalar_one()
    assert dep_pay.status == "pending_payment"
    assert float(dep_pay.amount) == 300.0

    # 2. Chapa webhook fulfills deposit
    async def fake_verify(tx_ref: str, http=None):
        amt = Decimal("300.00") if "-init-" in tx_ref else Decimal("700.00")
        return ChapaVerifyResult(tx_ref=tx_ref, amount=amt, currency="ETB", raw_status="success")

    monkeypatch.setattr(chapa_mod, "verify_tx_ref", fake_verify)

    dep_payload = json.dumps({"tx_ref": dep_ref, "status": "success"}).encode("utf-8")
    dep_sig = hmac.new(b"whsec_int_test", dep_payload, hashlib.sha256).hexdigest()
    wh_dep = await cust_ac.post(
        "/api/v1/payments/chapa/webhook",
        content=dep_payload,
        headers={"x-chapa-signature": dep_sig, "content-type": "application/json"},
    )
    assert wh_dep.status_code == 200, wh_dep.text

    # 3. Initialize remaining balance checkout (derives 700.00) and fulfill via webhook
    init_rem = await cust_ac.post(
        "/api/v1/payments/chapa/initialize",
        json={"bookingId": str(bk.id), "purpose": "booking", "remainingBalance": True},
    )
    assert init_rem.status_code == 200, init_rem.text
    rem_ref = init_rem.json()["txRef"]
    assert "-rem-" in rem_ref

    rem_payload = json.dumps({"tx_ref": rem_ref, "status": "success"}).encode("utf-8")
    rem_sig = hmac.new(b"whsec_int_test", rem_payload, hashlib.sha256).hexdigest()
    wh_rem = await cust_ac.post(
        "/api/v1/payments/chapa/webhook",
        content=rem_payload,
        headers={"x-chapa-signature": rem_sig, "content-type": "application/json"},
    )
    assert wh_rem.status_code == 200, wh_rem.text

    pay_rows = (
        await db_session.execute(
            select(Payment)
            .where(Payment.booking_id == bk.id)
            .order_by(Payment.created_at.asc())
        )
    ).scalars().all()
    assert len(pay_rows) == 2
    assert [float(p.amount) for p in pay_rows] == [300.0, 700.0]
    assert all(p.status == "payment_completed" and p.provider == "chapa" for p in pay_rows)

    refreshed_bk = (
        await db_session.execute(select(BookedService).where(BookedService.id == bk.id))
    ).scalar_one()
    assert float(refreshed_bk.total_amount) == 1000.0
