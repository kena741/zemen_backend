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
        "app.core.services.telebirr_payment_service.payment_writes.credit_wallet_topup",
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
