"""Telebirr payment service tests with mocked gateway."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.security.deps import AuthContext
from app.core.services.telebirr_client import (
    ResolvedTelebirrConfig,
    TelebirrOrderStatus,
)
from app.core.services.telebirr_payment_service import TelebirrPaymentService


def _cfg() -> ResolvedTelebirrConfig:
    return ResolvedTelebirrConfig(
        fabric_app_id="fab",
        app_secret="sec",
        merchant_app_id="mapp",
        merchant_code="mcode",
        private_key="-----BEGIN PRIVATE KEY-----\nX\n-----END PRIVATE KEY-----\n",
        base_url="https://example.test",
        web_base_url="https://example.test/pay?",
        notify_url="https://api.example.com/api/v1/payments/telebirr/notify",
        verify_ssl=False,
    )


def _svc() -> TelebirrPaymentService:
    return TelebirrPaymentService(
        db=AsyncMock(),
        app_settings_repo=MagicMock(),
        provider_repo=MagicMock(),
        service_repo=MagicMock(),
        chapa_payment_service=MagicMock(),
    )


@pytest.mark.asyncio
async def test_initialize_rejects_bad_amount(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))
    ctx = AuthContext(user_id=uuid4(), email=None, roles=["customer"], customer_id=uuid4())
    with pytest.raises(HTTPException) as exc:
        await svc.initialize_checkout(
            ctx=ctx,
            amount=0.5,
            return_url="https://web.example/pay/done",
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_initialize_success(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    async def fake_create(**kwargs):
        return SimpleNamespace(
            checkout_url="https://pay.example/c",
            raw_request="appid=1&sign=x",
            merch_order_id=kwargs["merch_order_id"],
            prepay_id="prepay1",
            merchant_app_id="mapp",
            merch_code="mcode",
            amount="10.00",
        )

    monkeypatch.setattr(
        "app.core.services.telebirr_payment_service.create_checkout",
        fake_create,
    )
    ctx = AuthContext(user_id=uuid4(), email=None, roles=["customer"], customer_id=uuid4())
    res = await svc.initialize_checkout(
        ctx=ctx,
        amount=10,
        purpose="wallet",
        return_url="https://web.example/pay/done",
        mode="h5",
    )
    assert res["status"] == "success"
    assert res["amount"] == "10.00"
    assert res["prepayId"] == "prepay1"
    assert res["txRef"]


@pytest.mark.asyncio
async def test_notify_ack_when_not_paid(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    async def fake_query(**kwargs):
        return TelebirrOrderStatus(
            paid=False,
            failed=False,
            trade_status="WAITING_PAY",
            amount="",
            payment_order_id=None,
            merch_order_id=kwargs["merch_order_id"],
            trans_id="",
        )

    monkeypatch.setattr(
        "app.core.services.telebirr_payment_service.query_order_status",
        fake_query,
    )
    body, code = await svc.handle_notify({"merch_order_id": "abc123"})
    assert code == 200
    assert body["success"] is True


@pytest.mark.asyncio
async def test_verify_wallet_credits(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    async def fake_query(**kwargs):
        return TelebirrOrderStatus(
            paid=True,
            failed=False,
            trade_status="PAY_SUCCESS",
            amount="25.00",
            payment_order_id="p1",
            merch_order_id=kwargs["merch_order_id"],
            trans_id="t1",
        )

    monkeypatch.setattr(
        "app.core.services.telebirr_payment_service.query_order_status",
        fake_query,
    )
    credit = AsyncMock(
        return_value={
            "status": "success",
            "purpose": "wallet",
            "tx_ref": "abc",
            "amount": "25.00",
            "created": True,
        }
    )
    monkeypatch.setattr(
        "app.core.services.telebirr_payment_service.PaymentService.credit_wallet_topup",
        credit,
    )
    ctx = AuthContext(user_id=uuid4(), email=None, roles=["customer"], customer_id=uuid4())
    res = await svc.verify(ctx=ctx, tx_ref="abc", purpose="wallet", amount=25)
    assert res["status"] == "success"
    assert res["gateway"] == "telebirr"
    credit.assert_awaited_once()
    assert credit.await_args.kwargs["amount"] == Decimal("25.00")
    assert credit.await_args.kwargs["payment_type"] == "telebirr"


@pytest.mark.asyncio
async def test_verify_pending_returns_202(monkeypatch):
    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    async def fake_query(**kwargs):
        return TelebirrOrderStatus(
            paid=False,
            failed=False,
            trade_status="WAITING_PAY",
            amount="",
            payment_order_id=None,
            merch_order_id="abc",
            trans_id="",
        )

    monkeypatch.setattr(
        "app.core.services.telebirr_payment_service.query_order_status",
        fake_query,
    )
    ctx = AuthContext(user_id=uuid4(), email=None, roles=["customer"], customer_id=uuid4())
    with pytest.raises(HTTPException) as exc:
        await svc.verify(ctx=ctx, tx_ref="abc", purpose="wallet", amount=10)
    assert exc.value.status_code == 202


@pytest.mark.asyncio
async def test_verify_wallet_calls_credit_wallet_topup_with_user_id(monkeypatch):
    """Ensure TelebirrPaymentService.verify passes user_id (not ctx) to WalletPaymentService."""
    from app.core.services.payment_service import wallet_payments as wp_mod

    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    async def fake_query(**kwargs):
        return TelebirrOrderStatus(
            paid=True,
            failed=False,
            trade_status="PAY_SUCCESS",
            amount="50.00",
            payment_order_id="p1",
            merch_order_id=kwargs["merch_order_id"],
            trans_id="t1",
        )

    monkeypatch.setattr(
        "app.core.services.telebirr_payment_service.query_order_status",
        fake_query,
    )

    cust_id = uuid4()
    user_id = uuid4()
    fake_cust_repo = MagicMock()
    fake_cust_repo.get_by_user_id = AsyncMock(return_value=SimpleNamespace(id=cust_id, user_id=user_id))
    monkeypatch.setattr(wp_mod, "CustomerRepository", lambda _db: fake_cust_repo)

    apply_mock = AsyncMock(return_value=(SimpleNamespace(id=uuid4(), amount="50.00"), True))
    monkeypatch.setattr(wp_mod.ledger, "apply_ledger", apply_mock)

    ctx = AuthContext(user_id=user_id, email=None, roles=["customer"], customer_id=cust_id)
    res = await svc.verify(ctx=ctx, tx_ref="abc123", purpose="wallet", amount=50)
    assert res["status"] == "success"
    assert res["gateway"] == "telebirr"
    apply_mock.assert_awaited_once()
    assert apply_mock.await_args.kwargs["owner_id"] == cust_id
    assert apply_mock.await_args.kwargs["is_credit"] is True


@pytest.mark.asyncio
async def test_finalize_booking_telebirr_does_not_deduct_customer_wallet(monkeypatch):
    """Telebirr booking payment must record Payment without calling ledger.apply_ledger to debit wallet."""
    from app.core.services.payment_service import BookingPaymentService
    from app.core.services.payment_service import booking_payments as bp_mod

    booking_id = uuid4()
    cust_id = uuid4()
    ctx = AuthContext(user_id=uuid4(), email=None, roles=["customer"], customer_id=cust_id)
    booking = SimpleNamespace(
        id=booking_id,
        customer_id=cust_id,
        provider_id=uuid4(),
        status="accepted",
        payment_completed=False,
        payment_status="pending_payment",
        payment_type=None,
        next_cycle_due=False,
        total_amount=Decimal("200.00"),
        sub_total=Decimal("200.00"),
        price=Decimal("200.00"),
        service_details=None,
        extra_charge_amount=None,
    )

    ledger_mock = AsyncMock()
    monkeypatch.setattr(bp_mod.ledger, "apply_ledger", ledger_mock)

    fake_booking_repo = MagicMock()
    fake_booking_repo.get_booking_entity = AsyncMock(return_value=booking)
    fake_booking_repo.flush_changes = AsyncMock()

    fake_pay_repo = MagicMock()
    fake_pay_repo.get_by_provider_ref = AsyncMock(return_value=None)
    fake_pay_repo.create_completed = AsyncMock(return_value=SimpleNamespace(id=uuid4()))
    fake_pay_repo.cancel_other_pending_for_booking = AsyncMock(return_value=0)
    fake_pay_repo.sum_completed_for_booking = AsyncMock(return_value=Decimal("0"))

    svc = BookingPaymentService(
        MagicMock(),
        booking_repo=fake_booking_repo,
        payment_repo=fake_pay_repo,
    )
    res = await svc.finalize_telebirr_payment(
        ctx=ctx,
        booking_id=booking_id,
        tx_ref="tb-ref-1",
        amount=Decimal("200.00"),
    )
    assert res["status"] == "success"
    assert res["created"] is True
    ledger_mock.assert_not_called()
    fake_pay_repo.create_completed.assert_awaited_once()


@pytest.mark.asyncio
async def test_telebirr_initialize_booking_derives_prepayment_and_remaining(monkeypatch):
    """Telebirr booking init derives amount server-side and creates pending_payment row."""
    from app.core.services import telebirr_payment_service as tb_mod
    from app.core.services.payment_service import booking_payments as bp_mod

    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    cust_id = uuid4()
    booking_id = uuid4()
    booking = SimpleNamespace(
        id=booking_id,
        customer_id=cust_id,
        provider_id=uuid4(),
        status="accepted",
        payment_completed=False,
        total_amount=Decimal("300.00"),
        sub_total=Decimal("1000.00"),
        price=Decimal("1000.00"),
        service_details={"fullTotalAmount": 1000.0, "prePayment": True, "prePaymentAmount": 300.0},
        extra_charge_amount=None,
    )

    class FakeBookingRepo:
        def __init__(self, _db):
            pass

        async def get_booking_entity(self, _bid):
            return booking

    created_payments = []

    class FakePayRepo:
        def __init__(self, _db):
            pass

        async def sum_completed_for_booking(self, _bid):
            return Decimal("300.00")

        async def create_payment(self, **kwargs):
            created_payments.append(kwargs)
            return SimpleNamespace(id=uuid4(), **kwargs)

    monkeypatch.setattr(bp_mod, "MobileBookingRepository", FakeBookingRepo)
    monkeypatch.setattr(bp_mod, "PaymentRepository", FakePayRepo)
    monkeypatch.setattr(tb_mod, "PaymentRepository", FakePayRepo)

    captured_amounts = []

    async def fake_create(**kwargs):
        captured_amounts.append((kwargs["amount"], kwargs["merch_order_id"]))
        return SimpleNamespace(
            checkout_url="https://pay.example/c",
            raw_request="appid=1",
            merch_order_id=kwargs["merch_order_id"],
            prepay_id="prepay1",
            merchant_app_id="mapp",
            merch_code="mcode",
            amount=f"{kwargs['amount']:.2f}",
        )

    monkeypatch.setattr(tb_mod, "create_checkout", fake_create)
    ctx = AuthContext(user_id=uuid4(), email=None, roles=["customer"], customer_id=cust_id)

    # 1. Deposit init ignores tampered client amount and uses 300.00
    res_init = await svc.initialize_checkout(
        ctx=ctx,
        amount=1.0,
        purpose="booking",
        booking_id=booking_id,
        return_url="https://web.example/pay/done",
    )
    assert res_init["amount"] == "300.00"
    assert created_payments[-1]["status"] == "pending_payment"
    assert created_payments[-1]["amount"] == Decimal("300.00")
    assert captured_amounts[-1][1].startswith("apiinit")

    # 2. Remaining balance init derives 1000 - 300 = 700.00
    booking.payment_completed = True
    res_rem = await svc.initialize_checkout(
        ctx=ctx,
        purpose="booking",
        booking_id=booking_id,
        remaining_balance=True,
        return_url="https://web.example/pay/done",
    )
    assert res_rem["amount"] == "700.00"
    assert created_payments[-1]["amount"] == Decimal("700.00")
    assert captured_amounts[-1][1].startswith("apirem")


@pytest.mark.asyncio
async def test_telebirr_notify_fulfills_pending_booking(monkeypatch):
    from app.core.services import telebirr_payment_service as tb_mod

    svc = _svc()
    monkeypatch.setattr(svc, "_config", AsyncMock(return_value=_cfg()))

    booking_id = uuid4()
    cust_id = uuid4()
    booking = SimpleNamespace(
        id=booking_id,
        customer_id=cust_id,
        status="accepted",
        payment_completed=False,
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
        amount=Decimal("300.00"),
        status="pending_payment",
    )

    async def fake_query(**kwargs):
        return TelebirrOrderStatus(
            paid=True,
            failed=False,
            trade_status="PAY_SUCCESS",
            amount="300.00",
            payment_order_id="p1",
            merch_order_id=kwargs["merch_order_id"],
            trans_id="t1",
        )

    monkeypatch.setattr(tb_mod, "query_order_status", fake_query)

    fake_booking_repo = MagicMock()
    fake_booking_repo.get_booking_entity = AsyncMock(return_value=booking)
    monkeypatch.setattr(tb_mod, "MobileBookingRepository", lambda _db: fake_booking_repo)

    fake_pay_repo = MagicMock()
    fake_pay_repo.get_by_provider_ref = AsyncMock(return_value=pending_pay)
    monkeypatch.setattr(tb_mod, "PaymentRepository", lambda _db: fake_pay_repo)

    apply_mock = AsyncMock(return_value={"status": "success", "created": True})
    monkeypatch.setattr(tb_mod.PaymentService, "apply_booking_payment", apply_mock)

    body, code = await svc.handle_notify({"merch_order_id": "apiinit123456"})
    assert code == 200
    assert body["success"] is True
    apply_mock.assert_awaited_once()
    assert apply_mock.await_args.kwargs["paid_amount"] == Decimal("300.00")
    assert apply_mock.await_args.kwargs["remaining_balance"] is False
