"""Integration tests for Mobile Payments and Wallet APIs."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.v1.routers.payments import get_chapa_payment_service
from app.api.v1.routers.wallet import get_wallet_service
from app.config import settings
from app.core.security.deps import AuthContext
from app.core.services.chapa_fee import ChapaCharge
from app.domain.finance import (
    CountryTaxDomain,
    EnrichedWalletTransactionDomain,
    ProviderPaymentMethodDomain,
    WithdrawalDomain,
)


@pytest.fixture
def mock_payment_service():
    return AsyncMock()


@pytest.fixture
def mock_wallet_service():
    return AsyncMock()


def test_payments_settings_and_banks(api_client, mock_payment_service):
    mock_payment_service.get_payment_settings.return_value = {
        "chapaPublicKey": "CHAPUBK_TEST-mobile-key",
        "isTest": True,
        "currency": "ETB",
        "paymentMethods": ["chapa", "wallet"],
    }
    mock_payment_service.list_taxes.return_value = [
        CountryTaxDomain(id=1, name="VAT", country="Ethiopia", value=15.0)
    ]
    mock_payment_service.list_supported_banks.return_value = [
        {"id": "cbe", "name": "Commercial Bank of Ethiopia", "code": "CBE"}
    ]

    client = api_client()
    client.app.dependency_overrides[get_chapa_payment_service] = lambda: mock_payment_service

    # Settings
    res_set = client.get("/api/v1/payments/settings")
    assert res_set.status_code == 200
    assert res_set.json()["chapaPublicKey"] == "CHAPUBK_TEST-mobile-key"

    # Taxes
    res_tax = client.get("/api/v1/payments/taxes")
    assert res_tax.status_code == 200
    assert len(res_tax.json()) == 1
    assert res_tax.json()[0]["value"] == 15.0

    # Banks
    res_bnk = client.get("/api/v1/payments/chapa/banks")
    assert res_bnk.status_code == 200
    assert len(res_bnk.json()) == 1
    assert res_bnk.json()[0]["code"] == "CBE"


def test_chapa_verifications(api_client, mock_payment_service, monkeypatch):
    prov_id = uuid4()
    srv_id = uuid4()

    mock_payment_service.verify_provider_activation.return_value = {
        "status": "success",
        "activation_paid": True,
    }
    mock_payment_service.verify_service_tier_payment.return_value = {
        "status": "success",
        "service_tier_max": 10,
    }
    mock_payment_service.verify_featured_request_payment.return_value = {
        "status": "success",
        "feature": True,
    }

    unauth_client = api_client()
    unauth_client.app.dependency_overrides[get_chapa_payment_service] = lambda: mock_payment_service
    assert unauth_client.post(
        "/api/v1/payments/provider-activation/verify",
        json={"txRef": "tx_act_123", "providerId": str(prov_id), "amount": 500.0},
    ).status_code == 401
    assert unauth_client.post(
        "/api/v1/payments/featured-request/verify",
        json={
            "txRef": "tx_feat_123",
            "providerId": str(prov_id),
            "serviceId": str(srv_id),
            "amount": 250.0,
        },
    ).status_code == 401
    assert unauth_client.post(
        "/api/v1/payments/chapa/initialize",
        json={"amount": 250.0, "currency": "ETB"},
    ).status_code == 401

    provider_ctx = AuthContext(
        user_id=uuid4(),
        email="provider@example.com",
        roles=["provider"],
        provider_id=prov_id,
    )
    prov_client = api_client(auth_context=provider_ctx)
    prov_client.app.dependency_overrides[get_chapa_payment_service] = lambda: mock_payment_service

    # Activation verify
    res_act = prov_client.post(
        "/api/v1/payments/provider-activation/verify",
        json={"txRef": "tx_act_123", "providerId": str(prov_id), "amount": 500.0},
    )
    assert res_act.status_code == 200
    assert res_act.json()["activation_paid"] is True

    # Tier verify
    res_tier = prov_client.post(
        "/api/v1/payments/service-tier/verify",
        json={"txRef": "tx_tier_123", "providerId": str(prov_id), "tierMax": 10, "amount": 1000.0},
    )
    assert res_tier.status_code == 200
    assert res_tier.json()["service_tier_max"] == 10

    # Featured verify
    res_feat = prov_client.post(
        "/api/v1/payments/featured-request/verify",
        json={
            "txRef": "tx_feat_123",
            "providerId": str(prov_id),
            "serviceId": str(srv_id),
            "amount": 250.0,
        },
    )
    assert res_feat.status_code == 200
    assert res_feat.json()["feature"] is True

    # Chapa initialize checkout test
    mock_payment_service.initialize_payment = AsyncMock(
        return_value={
            "status": "success",
            "checkout_url": "https://checkout.chapa.co/checkout/web/mock123",
            "tx_ref": "tx-init-test",
            "message": "Hosted Link",
        }
    )
    monkeypatch.setattr(
        "app.api.v1.routers.payments.bookings.PaymentRepository.get_by_provider_ref",
        AsyncMock(return_value=None),
    )
    res_init = prov_client.post(
        "/api/v1/payments/chapa/initialize",
        json={
            "amount": 250.0,
            "currency": "ETB",
            "email": "test@user.com",
            "firstName": "John",
            "lastName": "Doe",
            "txRef": "tx-init-test",
        },
    )
    assert res_init.status_code == 200
    assert res_init.json()["checkoutUrl"] == "https://checkout.chapa.co/checkout/web/mock123"
    assert res_init.json()["txRef"] == "tx-init-test"

    # GET /plans test
    mock_payment_service.list_subscription_plans = AsyncMock(
        return_value=[
            {
                "id": 1,
                "title": "Starter Plan",
                "description": "Up to 2 services",
                "price": 500.0,
                "service_limit": 2,
                "duration": "1 Month",
                "plan_type": "tier",
                "active": True,
            }
        ]
    )
    res_plans = unauth_client.get("/api/v1/payments/plans")
    assert res_plans.status_code == 200
    assert len(res_plans.json()) == 1
    assert res_plans.json()[0]["serviceLimit"] == 2

    # POST /service-tier/initiate test
    mock_payment_service.initiate_tier_purchase = AsyncMock(
        return_value={
            "status": "success",
            "checkout_url": "https://checkout.chapa.co/checkout/web/tier-init-123",
            "tx_ref": "tier-prov-123",
            "message": "Hosted Link",
        }
    )

    res_tier_init = prov_client.post(
        "/api/v1/payments/service-tier/initiate",
        json={"planId": 1},
    )
    assert res_tier_init.status_code == 200
    assert res_tier_init.json()["checkoutUrl"] == "https://checkout.chapa.co/checkout/web/tier-init-123"
    assert res_tier_init.json()["txRef"] == "tier-prov-123"


def test_chapa_verify_routes_booking_to_verify_and_apply(api_client, monkeypatch):
    from unittest.mock import patch

    booking_id = uuid4()
    cust_id = uuid4()
    user_id = uuid4()

    assert api_client().post(
        "/api/v1/payments/chapa/verify",
        json={"txRef": "tx-bkg-123", "purpose": "booking", "bookingId": str(booking_id)},
    ).status_code == 401

    cust_ctx = AuthContext(
        user_id=user_id,
        email="cust@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    cust_client = api_client(auth_context=cust_ctx)
    mock_svc = AsyncMock()
    mock_svc.chapa_http = None
    cust_client.app.dependency_overrides[get_chapa_payment_service] = lambda: mock_svc

    apply_mock = AsyncMock(
        return_value={
            "status": "success",
            "purpose": "booking",
            "tx_ref": "tx-bkg-123",
            "booking_id": str(booking_id),
            "amount": "500.00",
            "created": True,
        }
    )
    with patch("app.api.v1.routers.payments.bookings.PaymentService.verify_and_apply", apply_mock):
        res = cust_client.post(
            "/api/v1/payments/chapa/verify",
            json={
                "txRef": "tx-bkg-123",
                "purpose": "booking",
                "bookingId": str(booking_id),
                "remainingBalance": True,
            },
        )
    assert res.status_code == 200
    assert res.json()["status"] == "success"
    apply_mock.assert_awaited_once()
    assert apply_mock.await_args.kwargs["purpose"] == "booking"
    assert apply_mock.await_args.kwargs["booking_id"] == booking_id
    assert apply_mock.await_args.kwargs["remaining_balance"] is True


def test_chapa_webhook_signature_and_booking_fulfillment(api_client, monkeypatch):
    import hashlib
    import hmac
    import json
    from decimal import Decimal
    from types import SimpleNamespace
    from unittest.mock import patch
    from app.config import settings
    from app.core.services.chapa_client import ChapaVerifyResult

    monkeypatch.setattr(settings, "CHAPA_WEBHOOK_SECRET", "whsec_test_123")
    booking_id = uuid4()
    cust_id = uuid4()
    tx_ref = f"bkg-{booking_id.hex[:8]}-rem-abc1"

    client = api_client()
    mock_svc = AsyncMock()
    mock_svc.chapa_http = None
    client.app.dependency_overrides[get_chapa_payment_service] = lambda: mock_svc

    payload_bytes = json.dumps({"tx_ref": tx_ref, "status": "success"}).encode("utf-8")

    # Bad signature -> 401
    bad_res = client.post(
        "/api/v1/payments/chapa/webhook",
        content=payload_bytes,
        headers={"x-chapa-signature": "bad-sig", "content-type": "application/json"},
    )
    assert bad_res.status_code == 401

    good_sig = hmac.new(b"whsec_test_123", payload_bytes, hashlib.sha256).hexdigest()
    booking = SimpleNamespace(
        id=booking_id,
        customer_id=cust_id,
        status="accepted",
        payment_completed=True,
        total_amount=Decimal("300.00"),
        sub_total=Decimal("1000.00"),
        price=Decimal("1000.00"),
        service_details={"fullTotalAmount": 1000.0},
        extra_charge_amount=None,
    )
    pending_pay = SimpleNamespace(
        id=uuid4(),
        booking_id=booking_id,
        customer_id=cust_id,
        amount=Decimal("700.00"),
        currency="ETB",
        payment_method="chapa",
        provider_ref=tx_ref,
        status="pending_payment",
    )

    fake_pay_repo = AsyncMock()
    fake_pay_repo.get_by_provider_ref = AsyncMock(return_value=pending_pay)
    apply_mock = AsyncMock(
        return_value={"status": "success", "purpose": "booking", "tx_ref": tx_ref, "created": True}
    )

    with (
        patch(
            "app.api.v1.routers.payments.bookings.chapa_client.verify_tx_ref",
            AsyncMock(
                return_value=ChapaVerifyResult(
                    tx_ref=tx_ref, amount=Decimal("700.00"), currency="ETB", raw_status="success"
                )
            ),
        ),
        patch(
            "app.api.v1.routers.payments.bookings.PaymentRepository",
            return_value=fake_pay_repo,
        ),
        patch("app.core.services.payment_service.chapa_confirm.PaymentRepository", return_value=fake_pay_repo),
        patch(
            "app.core.services.payment_service.chapa_confirm.BookingPaymentService",
            return_value=SimpleNamespace(
                booking_repo=SimpleNamespace(get_booking_entity=AsyncMock(return_value=booking)),
                apply_booking_payment=apply_mock,
            ),
        ),
    ):
        ok_res = client.post(
            "/api/v1/payments/chapa/webhook",
            content=payload_bytes,
            headers={"x-chapa-signature": good_sig, "content-type": "application/json"},
        )
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "success"
    apply_mock.assert_awaited_once()
    assert apply_mock.await_args.kwargs["remaining_balance"] is True
    assert apply_mock.await_args.kwargs["paid_amount"] == Decimal("700.00")



def test_wallet_balance_and_transactions(api_client, mock_wallet_service):
    user_id = uuid4()
    cust_id = uuid4()

    mock_wallet_service.get_balance.return_value = 1250.50
    mock_wallet_service.list_transactions.return_value = [
        EnrichedWalletTransactionDomain(
            id=uuid4(),
            amount="500.00",
            is_credit=True,
            note="Refund for booking",
            type="customer",
        )
    ]

    ctx = AuthContext(
        user_id=user_id,
        email="customer@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_wallet_service] = lambda: mock_wallet_service

    # Balance
    res_bal = client.get("/api/v1/wallet/balance")
    assert res_bal.status_code == 200
    assert res_bal.json()["balance"] == 1250.50

    # Transactions
    res_tx = client.get("/api/v1/wallet/transactions")
    assert res_tx.status_code == 200
    assert len(res_tx.json()["items"]) == 1
    assert res_tx.json()["items"][0]["amount"] == "500.00"


def test_provider_withdrawals_and_payment_methods(api_client, mock_wallet_service, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENTS_WRITES_ENABLED", True)
    user_id = uuid4()
    prov_id = uuid4()
    w_id = uuid4()
    pm_id = uuid4()

    mock_wallet_service.list_withdrawals.return_value = [
        WithdrawalDomain(
            id=w_id,
            provider_id=prov_id,
            amount=600.0,
            payment_status="pending",
        )
    ]
    mock_wallet_service.request_withdrawal.return_value = WithdrawalDomain(
        id=w_id,
        provider_id=prov_id,
        amount=600.0,
        payment_status="pending",
    )
    mock_wallet_service.list_payment_methods.return_value = [
        ProviderPaymentMethodDomain(
            id=pm_id,
            provider_id=prov_id,
            bank_name="Dashen Bank",
            account_number="543210987654",
        )
    ]
    mock_wallet_service.create_payment_method.return_value = ProviderPaymentMethodDomain(
        id=pm_id,
        provider_id=prov_id,
        bank_name="Dashen Bank",
        account_number="543210987654",
    )

    ctx = AuthContext(
        user_id=user_id,
        email="provider@example.com",
        roles=["provider"],
        provider_id=prov_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_wallet_service] = lambda: mock_wallet_service

    # List withdrawals
    res_w = client.get("/api/v1/wallet/withdrawals")
    assert res_w.status_code == 200
    assert len(res_w.json()["items"]) == 1

    # Request withdrawal
    res_rw = client.post(
        "/api/v1/wallet/withdrawals",
        json={"amount": 600.0, "paymentMethodId": str(pm_id)},
    )
    assert res_rw.status_code == 201
    assert float(res_rw.json()["amount"]) == 600.0

    # List payment methods
    res_pm = client.get("/api/v1/wallet/payment-methods")
    assert res_pm.status_code == 200
    assert len(res_pm.json()) == 1

    # Add payment method
    res_cpm = client.post(
        "/api/v1/wallet/payment-methods",
        json={"bankName": "Dashen Bank", "accountNumber": "543210987654"},
    )
    assert res_cpm.status_code == 201
    assert res_cpm.json()["bankName"] == "Dashen Bank"

    # Delete payment method
    res_dpm = client.delete(f"/api/v1/wallet/payment-methods/{pm_id}")
    assert res_dpm.status_code == 204


def test_chapa_initialize_booking_without_callback_url(api_client, mock_payment_service, monkeypatch):
    from decimal import Decimal
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    booking_id = uuid4()
    cust_id = uuid4()
    user_id = uuid4()
    ctx = AuthContext(
        user_id=user_id,
        email="cust@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    fake_booking = SimpleNamespace(
        id=booking_id,
        customer_id=cust_id,
        payment_completed=False,
        total_amount=Decimal("250.00"),
    )
    mock_payment_service.initialize_payment = AsyncMock(
        return_value={
            "status": "success",
            "checkout_url": "https://checkout.chapa.co/checkout/web/bkg123",
            "tx_ref": "bkg-test-init-1",
            "message": "Hosted Link",
        }
    )

    monkeypatch.setattr(settings, "CHAPA_CALLBACK_URL", None)
    monkeypatch.setattr(settings, "API_PUBLIC_URL", "https://staging.api.zemenservice.com")

    fake_ps = MagicMock()
    fake_ps.booking_payments.get_owned_booking = AsyncMock(return_value=fake_booking)
    fake_ps.resolve_booking_due = AsyncMock(return_value=(Decimal("250.00"), Decimal("250.00")))

    fake_pay_repo = MagicMock()
    fake_pay_repo.create_payment = AsyncMock()

    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_chapa_payment_service] = lambda: mock_payment_service

    charge = ChapaCharge(base=Decimal("250.00"), fee=Decimal("0.00"))
    with patch("app.api.v1.routers.payments.bookings.PaymentService", return_value=fake_ps), patch(
        "app.api.v1.routers.payments.bookings.PaymentRepository", return_value=fake_pay_repo
    ), patch(
        "app.api.v1.routers.payments.bookings.chapa_charge", AsyncMock(return_value=charge)
    ):
        res = client.post(
            "/api/v1/payments/chapa/initialize",
            json={
                "purpose": "booking",
                "bookingId": str(booking_id),
                "email": "cust@example.com",
            },
        )

    assert res.status_code == 200
    assert res.json()["checkoutUrl"] == "https://checkout.chapa.co/checkout/web/bkg123"
    assert mock_payment_service.initialize_payment.await_args.kwargs["callback_url"] is None
