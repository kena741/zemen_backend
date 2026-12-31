"""Unit tests for provider payment method schemas and ProviderPaymentMethodsService."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.api.v1.schemas.provider.payment_methods import (
    PaymentMethodOut,
    PaymentMethodPatch,
    PaymentMethodUpsert,
)
from app.core.services.provider.payment_methods_service import ProviderPaymentMethodsService
from app.domain.exceptions import (
    PaymentMethodConflictError,
    PaymentMethodNotFoundError,
    PaymentMethodValidationError,
)
from app.domain.finance import ProviderPaymentMethodDomain


class TestPaymentMethodSchemas:
    def test_upsert_normalizes_fields_and_rejects_blank_account(self):
        payload = PaymentMethodUpsert.model_validate(
            {
                "methodType": " BANK ",
                "holderName": "  Abebe Kebede  ",
                "bankName": " Commercial Bank of Ethiopia ",
                "accountNumber": " 1000123456789 ",
                "currency": " etb ",
            }
        )
        assert payload.method_type == "bank"
        assert payload.holder_name == "Abebe Kebede"
        assert payload.bank_name == "Commercial Bank of Ethiopia"
        assert payload.account_number == "1000123456789"
        assert payload.currency == "ETB"

        with pytest.raises(PydanticValidationError):
            PaymentMethodUpsert.model_validate({"accountNumber": "   "})

    def test_patch_allows_partial_update_without_account_number(self):
        patch = PaymentMethodPatch.model_validate(
            {"holderName": "  Updated Holder ", "isActive": False}
        )
        assert patch.model_dump(exclude_unset=True) == {
            "holder_name": "Updated Holder",
            "is_active": False,
        }

        with pytest.raises(PydanticValidationError):
            PaymentMethodPatch.model_validate({"accountNumber": "   "})

    def test_out_serializes_consistent_camel_case_provider_id(self):
        domain = ProviderPaymentMethodDomain(
            id=uuid4(),
            provider_id=uuid4(),
            method_type="bank",
            method_code="cbe",
            method_name="CBE",
            holder_name="Test Provider",
            account_number="1000123456789",
            bank_name="Commercial Bank of Ethiopia",
            is_active=True,
            is_default=True,
            currency="ETB",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        dumped = PaymentMethodOut.model_validate(domain).model_dump(by_alias=True)
        assert dumped["providerId"] == domain.provider_id
        assert "providerID" not in dumped
        assert dumped["holderName"] == "Test Provider"
        assert dumped["isDefault"] is True


def _make_method(
    provider_id=None,
    method_id=None,
    *,
    is_default: bool = True,
    is_active: bool = True,
    account_number: str = "1000123456789",
) -> ProviderPaymentMethodDomain:
    return ProviderPaymentMethodDomain(
        id=method_id or uuid4(),
        provider_id=provider_id or uuid4(),
        method_type="bank",
        method_code="cbe",
        method_name="Commercial Bank of Ethiopia",
        holder_name="Test Provider",
        account_number=account_number,
        bank_name="Commercial Bank of Ethiopia",
        is_active=is_active,
        is_default=is_default,
        currency="ETB",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


class TestProviderPaymentMethodsService:
    @pytest.fixture
    def repo(self):
        repo = MagicMock()
        repo.list_by_provider = AsyncMock(return_value=[])
        repo.get_owned_by_id = AsyncMock(return_value=None)
        repo.get_by_account = AsyncMock(return_value=None)
        repo.clear_default_for_provider = AsyncMock()
        repo.create_method = AsyncMock(side_effect=lambda d: d)
        repo.update_method = AsyncMock(return_value=None)
        repo.hard_delete_owned = AsyncMock(return_value=True)
        return repo

    @pytest.mark.asyncio
    async def test_list_and_get_ownership(self, repo):
        pid, mid = uuid4(), uuid4()
        svc = ProviderPaymentMethodsService(repo)
        await svc.list_payment_methods(pid, is_active=True)
        repo.list_by_provider.assert_awaited_once_with(pid, is_active=True)

        with pytest.raises(PaymentMethodNotFoundError):
            await svc.get_payment_method(pid, mid)

    @pytest.mark.asyncio
    async def test_upsert_creates_new_and_updates_existing_account(self, repo):
        pid = uuid4()
        svc = ProviderPaymentMethodsService(repo)

        created = await svc.upsert_payment_method(
            pid,
            {"bank_name": "Awash Bank", "account_number": "01320000111"},
        )
        assert created.method_name == "Awash Bank"
        assert created.method_code == "awash_bank"
        assert created.is_default is True
        repo.clear_default_for_provider.assert_awaited_once_with(pid)
        repo.create_method.assert_awaited_once()

        existing = _make_method(pid, account_number="01320000111")
        repo.get_by_account.return_value = existing
        repo.update_method.return_value = existing
        updated = await svc.upsert_payment_method(
            pid,
            {"account_number": "01320000111", "holder_name": "New Holder"},
        )
        assert updated.id == existing.id
        repo.clear_default_for_provider.assert_awaited_with(pid, keep_id=existing.id)

    @pytest.mark.asyncio
    async def test_update_handles_partial_patch_conflicts_and_deactivation(self, repo):
        pid, mid = uuid4(), uuid4()
        existing = _make_method(pid, mid, is_default=True, is_active=True)
        repo.get_owned_by_id.return_value = existing
        svc = ProviderPaymentMethodsService(repo)

        with pytest.raises(PaymentMethodValidationError):
            await svc.update_payment_method(pid, mid, {})

        repo.get_by_account.return_value = _make_method(pid, uuid4(), account_number="999")
        with pytest.raises(PaymentMethodConflictError):
            await svc.update_payment_method(pid, mid, {"account_number": "999"})

        repo.get_by_account.return_value = None
        repo.update_method.return_value = _make_method(
            pid, mid, is_default=False, is_active=False
        )
        deactivated = await svc.update_payment_method(pid, mid, {"is_active": False})
        assert deactivated.is_active is False
        assert deactivated.is_default is False
        patch_arg = repo.update_method.call_args.args[2]
        assert patch_arg["is_default"] is False

    @pytest.mark.asyncio
    async def test_delete_raises_when_missing_or_unowned(self, repo):
        repo.hard_delete_owned.return_value = False
        svc = ProviderPaymentMethodsService(repo)
        with pytest.raises(PaymentMethodNotFoundError):
            await svc.delete_payment_method(uuid4(), uuid4())
