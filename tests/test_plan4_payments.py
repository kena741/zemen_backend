from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import create_app
from app.core.security.deps import AuthContext
from app.core.services.chapa_client import verify_tx_ref
from app.core.services.commission import provider_net
from app.core.services.payment_service import (
    BookingSettlementService,
    GatewayVerificationService,
    WalletPaymentService,
    refund_note,
)
from app.config import settings


def test_payment_status_reports_enabled():
    client = TestClient(create_app())
    resp = client.get("/api/v1/payments/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is True
    assert body["chapaConfigured"] is False or "chapaConfigured" in body


def test_require_payment_writes_helper(monkeypatch):
    import pytest
    from app.core.security.payments import require_payment_writes

    monkeypatch.setattr(settings, "PAYMENTS_WRITES_ENABLED", False)
    with pytest.raises(HTTPException) as exc_info:
        require_payment_writes()
    assert exc_info.value.status_code == 503

    monkeypatch.setattr(settings, "PAYMENTS_WRITES_ENABLED", True)
    require_payment_writes()  # does not raise


def test_commission_uses_numeric_booking_amount_not_object():
    gross = Decimal("100")
    assert provider_net(gross, booking_commission=Decimal("15"), rule={"isFix": False, "value": 50}) == Decimal("85")
    assert provider_net(gross, booking_commission=None, rule={"isFix": True, "value": 10}) == Decimal("90")
    assert provider_net(gross, booking_commission=None, rule={"isFix": False, "value": 10}) == Decimal("90")
    assert provider_net(gross, booking_commission=None, rule=None) == Decimal("100")


def test_chapa_rejects_bad_ref_and_missing_env(monkeypatch):
    import asyncio

    monkeypatch.setattr(settings, "CHAPA_SECRET_KEY", "")
    try:
        asyncio.run(verify_tx_ref("bad"))
        raise AssertionError("expected invalid ref")
    except HTTPException as exc:
        assert exc.status_code == 400
    try:
        asyncio.run(verify_tx_ref("tx-abcdef"))
        raise AssertionError("expected missing env")
    except HTTPException as exc:
        assert exc.status_code == 503


def test_ledger_skips_duplicate_credit():
    import asyncio
    from app.core.services import ledger

    existing = SimpleNamespace(id=uuid4(), amount="10.00")

    async def _found(*_a, **_k):
        return existing

    with patch.object(ledger, "find_existing", _found):
        row, created = asyncio.run(
            ledger.apply_ledger(
                SimpleNamespace(),
                kind="customer",
                owner_id=uuid4(),
                user_id=uuid4(),
                amount=Decimal("10"),
                is_credit=True,
                note="Wallet top-up",
                transaction_id="tx-1",
                payment_type="chapa",
            )
        )
    assert created is False
    assert row is existing


def test_refund_rejects_completed_booking():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    ctx = AuthContext(
        user_id=uuid4(),
        email="a@b.com",
        roles=["customer"],
        customer_id=uuid4(),
    )
    booking = SimpleNamespace(
        id=uuid4(),
        customer_id=ctx.customer_id,
        customer_user_id=ctx.user_id,
        provider_id=uuid4(),
        status="completed",
        payment_completed=True,
    )

    fake_booking_repo = MagicMock()
    fake_booking_repo.get_booking_entity = AsyncMock(return_value=booking)
    svc = BookingSettlementService(MagicMock(), booking_repo=fake_booking_repo)
    try:
        asyncio.run(svc.refund_booking(ctx=ctx, booking_id=booking.id))
        raise AssertionError("expected conflict")
    except HTTPException as exc:
        assert exc.status_code == 409


def test_refund_note_is_stable_for_idempotency():
    booking_id = uuid4()
    assert refund_note(booking_id) == refund_note(booking_id)
    assert "cancel refund" in refund_note(booking_id)


def test_refund_booking_sums_payments_and_cancels_payment_rows():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    ctx = AuthContext(
        user_id=uuid4(),
        email="a@b.com",
        roles=["customer"],
        customer_id=uuid4(),
    )
    booking = SimpleNamespace(
        id=uuid4(),
        customer_id=ctx.customer_id,
        customer_user_id=ctx.user_id,
        provider_id=uuid4(),
        status="cancelled",
        payment_completed=True,
        payment_status="payment_completed",
        payment_type="wallet",
        total_amount=Decimal("1000.00"),
        sub_total=Decimal("1000.00"),
        price=Decimal("1000.00"),
    )

    fake_booking_repo = MagicMock()
    fake_booking_repo.get_booking_entity = AsyncMock(return_value=booking)
    fake_booking_repo.flush_changes = AsyncMock()

    fake_pay_repo = MagicMock()
    fake_pay_repo.sum_completed_for_booking = AsyncMock(return_value=Decimal("1000.00"))
    fake_pay_repo.cancel_completed_for_booking = AsyncMock(return_value=2)

    fake_cust_repo = MagicMock()
    fake_cust_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(id=ctx.customer_id, user_id=ctx.user_id))

    apply_mock = AsyncMock(return_value=(SimpleNamespace(id=uuid4(), amount="1000.00"), True))
    svc = BookingSettlementService(
        MagicMock(),
        booking_repo=fake_booking_repo,
        payment_repo=fake_pay_repo,
        customer_repo=fake_cust_repo,
    )

    with patch("app.core.services.payment_service.booking_settlement.ledger.apply_ledger", apply_mock):
        res = asyncio.run(svc.refund_booking(ctx=ctx, booking_id=booking.id))

    assert res["created"] is True
    assert res["amount"] == "1000.00"
    fake_pay_repo.cancel_completed_for_booking.assert_awaited_once_with(booking.id)
    assert booking.payment_status == "payment_cancelled"
    assert booking.payment_completed is False


def test_wallet_payment_service_request_and_cancel_withdrawal():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    prov_id = uuid4()
    method_id = uuid4()
    w_id = uuid4()
    ctx = AuthContext(user_id=uuid4(), email="p@b.com", roles=["provider"], provider_id=prov_id)

    prov_repo = MagicMock()
    prov_repo.get_by_id_for_update = AsyncMock(return_value=SimpleNamespace(id=prov_id, wallet_amount="500.00"))
    pm_repo = MagicMock()
    pm_repo.get_owned_by_id = AsyncMock(
        return_value=SimpleNamespace(
            bank_name="CBE",
            account_number="1000123",
            holder_name="Test",
            swift_code=None,
        )
    )
    w_repo = MagicMock()
    w_repo.sum_held_for_provider = AsyncMock(return_value=Decimal("0.00"))
    w_repo.create_withdrawal = AsyncMock(return_value=SimpleNamespace(id=w_id, payment_status="pending"))
    w_repo.get_owned_entity = AsyncMock(return_value=SimpleNamespace(id=w_id, payment_status="pending"))
    w_repo.mark_cancelled = AsyncMock(return_value=SimpleNamespace(id=w_id, payment_status="cancelled"))

    svc = WalletPaymentService(
        MagicMock(),
        provider_repo=prov_repo,
        payment_method_repo=pm_repo,
        withdrawal_repo=w_repo,
    )
    created = asyncio.run(
        svc.request_withdrawal(ctx=ctx, amount=Decimal("200.00"), payment_method_id=method_id, note="test")
    )
    assert created.id == w_id
    cancelled = asyncio.run(svc.cancel_pending_withdrawal(ctx=ctx, withdrawal_id=w_id))
    assert cancelled.payment_status == "cancelled"


def test_gateway_verification_service_dispatches_activation():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from app.core.services.chapa_client import ChapaVerifyResult

    prov_id = uuid4()
    ctx = AuthContext(user_id=uuid4(), email="p@b.com", roles=["provider"], provider_id=prov_id)
    prov_repo = MagicMock()
    prov_repo.get_by_id_for_update = AsyncMock(
        return_value=SimpleNamespace(
            id=prov_id,
            activation_tx_ref=None,
            activation_paid_at=None,
            service_tier_max=0,
        )
    )
    prov_repo.update_provider = AsyncMock()

    svc = GatewayVerificationService(MagicMock(), provider_repo=prov_repo)
    with patch(
        "app.core.services.payment_service.gateway_verification.chapa_client.verify_tx_ref",
        AsyncMock(
            return_value=ChapaVerifyResult(
                tx_ref="act-123456", amount=Decimal("500.00"), currency="ETB", raw_status="success"
            )
        ),
    ):
        res = asyncio.run(svc.verify_and_apply(ctx=ctx, tx_ref="act-123456", purpose="activation"))

    assert res["status"] == "success"
    assert res["purpose"] == "activation"
    prov_repo.update_provider.assert_awaited_once()
