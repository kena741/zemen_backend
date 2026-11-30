"""Unit tests for PaymentRepository and WalletTransactionRepository helpers."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.repositories.wallet_transaction_repo import WalletTransactionRepository


@pytest.mark.asyncio
async def test_find_customer_debit_builds_query():
    session = MagicMock()
    session.execute = AsyncMock(
        return_value=SimpleNamespace(scalar_one_or_none=lambda: SimpleNamespace(id=uuid4()))
    )
    repo = WalletTransactionRepository(session)
    row = await repo.find_customer_debit(
        transaction_id="booking-1",
        payment_type="telebirr",
    )
    assert row is not None
    session.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_by_provider_ref_empty_returns_none():
    session = MagicMock()
    session.execute = AsyncMock()
    repo = PaymentRepository(session)
    assert await repo.get_by_provider_ref("  ") is None
    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_get_by_provider_ref_queries():
    session = MagicMock()
    session.execute = AsyncMock(
        return_value=SimpleNamespace(scalar_one_or_none=lambda: SimpleNamespace(provider_ref="tx1"))
    )
    repo = PaymentRepository(session)
    row = await repo.get_by_provider_ref("tx1")
    assert row is not None
    assert row.provider_ref == "tx1"
    session.execute.assert_awaited_once()
