"""Core service for provider payout payment methods CRUD."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError

from app.domain.exceptions.provider import (
    PaymentMethodConflictError,
    PaymentMethodNotFoundError,
    PaymentMethodValidationError,
)
from app.domain.finance import ProviderPaymentMethodDomain
from app.persistence.repositories.provider_payment_method_repo import (
    ProviderPaymentMethodRepository,
)


class ProviderPaymentMethodsService:
    """Service coordinating provider payout bank/mobile-money method operations."""

    def __init__(self, payment_method_repo: ProviderPaymentMethodRepository) -> None:
        self.payment_method_repo = payment_method_repo

    async def list_payment_methods(
        self,
        provider_id: UUID,
        *,
        is_active: bool | None = None,
    ) -> list[ProviderPaymentMethodDomain]:
        return await self.payment_method_repo.list_by_provider(
            provider_id,
            is_active=is_active,
        )

    async def get_payment_method(
        self,
        provider_id: UUID,
        method_id: UUID,
    ) -> ProviderPaymentMethodDomain:
        method = await self.payment_method_repo.get_owned_by_id(provider_id, method_id)
        if not method:
            raise PaymentMethodNotFoundError(method_id)
        return method

    async def upsert_payment_method(
        self,
        provider_id: UUID,
        data: dict[str, Any],
    ) -> ProviderPaymentMethodDomain:
        payload = {k: v for k, v in data.items() if v is not None}
        account_number = str(payload.get("account_number") or "").strip()
        if not account_number:
            raise PaymentMethodValidationError("accountNumber is required.")
        payload["account_number"] = account_number

        method_type = str(payload.get("method_type") or "bank").strip().lower() or "bank"
        payload["method_type"] = method_type
        payload.setdefault("currency", "ETB")
        is_active = bool(payload.setdefault("is_active", True))
        method_name = payload.get("method_name") or payload.get("bank_name") or "Bank"
        payload["method_name"] = method_name
        payload["method_code"] = (
            payload.get("method_code") or str(method_name).lower().replace(" ", "_")
        )

        requested_default = payload.pop("is_default", None)
        make_default = bool(requested_default) if requested_default is not None else is_active
        if not is_active and requested_default is not True:
            make_default = False
        payload["is_default"] = make_default

        existing = await self.payment_method_repo.get_by_account(
            provider_id, method_type, account_number
        )
        try:
            if existing is not None:
                if make_default:
                    await self.payment_method_repo.clear_default_for_provider(
                        provider_id, keep_id=existing.id
                    )
                updated = await self.payment_method_repo.update_method(
                    existing.id, provider_id, payload
                )
                assert updated is not None
                return updated

            if make_default:
                await self.payment_method_repo.clear_default_for_provider(provider_id)

            now = datetime.now(timezone.utc)
            domain = ProviderPaymentMethodDomain(
                id=uuid4(),
                provider_id=provider_id,
                method_type=method_type,
                method_code=payload["method_code"],
                method_name=method_name,
                holder_name=payload.get("holder_name"),
                account_number=account_number,
                swift_code=payload.get("swift_code"),
                bank_name=payload.get("bank_name"),
                branch_city=payload.get("branch_city"),
                branch_country=payload.get("branch_country"),
                is_active=is_active,
                is_default=make_default,
                currency=payload["currency"],
                metadata={},
                created_at=now,
                updated_at=now,
            )
            return await self.payment_method_repo.create_method(domain)
        except IntegrityError as exc:
            raise PaymentMethodConflictError() from exc

    async def update_payment_method(
        self,
        provider_id: UUID,
        method_id: UUID,
        patch: dict[str, Any],
    ) -> ProviderPaymentMethodDomain:
        existing = await self.payment_method_repo.get_owned_by_id(provider_id, method_id)
        if not existing:
            raise PaymentMethodNotFoundError(method_id)

        cleaned = {k: v for k, v in patch.items() if v is not None}
        if not cleaned:
            raise PaymentMethodValidationError(
                "No valid payment method fields provided for update."
            )

        if "account_number" in cleaned or "method_type" in cleaned:
            target_type = cleaned.get("method_type", existing.method_type)
            target_account = cleaned.get("account_number", existing.account_number)
            if target_account:
                conflict = await self.payment_method_repo.get_by_account(
                    provider_id, target_type, target_account, exclude_id=method_id
                )
                if conflict is not None:
                    raise PaymentMethodConflictError()

        if cleaned.get("is_active") is False and cleaned.get("is_default") is not True:
            cleaned["is_default"] = False

        if cleaned.get("is_default") is True:
            await self.payment_method_repo.clear_default_for_provider(
                provider_id, keep_id=method_id
            )

        try:
            updated = await self.payment_method_repo.update_method(
                method_id, provider_id, cleaned
            )
        except IntegrityError as exc:
            raise PaymentMethodConflictError() from exc

        if not updated:
            raise PaymentMethodNotFoundError(method_id)
        return updated

    async def delete_payment_method(self, provider_id: UUID, method_id: UUID) -> None:
        deleted = await self.payment_method_repo.hard_delete_owned(method_id, provider_id)
        if not deleted:
            raise PaymentMethodNotFoundError(method_id)
