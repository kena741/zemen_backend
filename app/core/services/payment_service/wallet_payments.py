"""Wallet top-ups and provider withdrawal requests/cancellations."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import ledger
from app.core.services.payment_service.pricing import WALLET_TOPUP_NOTE
from app.domain.finance import WithdrawalDomain
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.provider_payment_method_repo import ProviderPaymentMethodRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.withdrawal_repo import WithdrawalRepository
from app.persistence.sqlalchemy.models import WithdrawalHistory


class WalletPaymentService:
    """Manages gateway wallet top-ups and provider withdrawal lifecycle."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        customer_repo: CustomerRepository | None = None,
        provider_repo: ProviderRepository | None = None,
        payment_method_repo: ProviderPaymentMethodRepository | None = None,
        withdrawal_repo: WithdrawalRepository | None = None,
    ) -> None:
        self.db = db
        self.customer_repo = customer_repo or CustomerRepository(db)
        self.provider_repo = provider_repo or ProviderRepository(db)
        self.payment_method_repo = payment_method_repo or ProviderPaymentMethodRepository(db)
        self.withdrawal_repo = withdrawal_repo or WithdrawalRepository(db)

    async def resolve_topup_owner_id(self, *, user_id: UUID, account_type: str) -> UUID:
        """Resolve customer or provider profile ID for a wallet top-up."""
        if account_type == "customer":
            customer = await self.customer_repo.get_by_user_id(user_id)
            if customer is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Customer profile required",
                )
            return customer.id
        provider = await self.provider_repo.get_by_user_id(user_id)
        if provider is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Provider profile required",
            )
        return provider.id

    async def credit_topup(
        self,
        *,
        user_id: UUID,
        tx_ref: str,
        amount: Decimal,
        account_type: str = "customer",
        payment_type: str = "telebirr",
    ) -> dict:
        """Idempotently credit customer or provider wallet for a confirmed gateway top-up."""
        kind = (account_type or "customer").strip().lower()
        if kind not in {"customer", "provider"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid accountType")
        tx_clean = (tx_ref or "").strip()
        if not tx_clean:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="tx_ref is required")
        if amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Amount must be greater than 0",
            )

        owner_id = await self.resolve_topup_owner_id(user_id=user_id, account_type=kind)
        row, created = await ledger.apply_ledger(
            self.db,
            kind=kind,
            owner_id=owner_id,
            user_id=user_id,
            amount=amount,
            is_credit=True,
            note=WALLET_TOPUP_NOTE,
            transaction_id=tx_clean,
            payment_type=payment_type,
        )
        return {
            "status": "success",
            "purpose": "wallet",
            "tx_ref": tx_clean,
            "amount": row.amount,
            "created": created,
            "id": str(row.id),
            "accountType": kind,
        }

    async def request_withdrawal(
        self,
        *,
        ctx: AuthContext,
        amount: Decimal,
        payment_method_id: UUID | None,
        note: str | None,
    ) -> WithdrawalDomain:
        """Validate provider wallet balance & payout method, then create a pending withdrawal."""
        if ctx.provider_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")
        if amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Amount must be greater than 0",
            )

        # Lock provider row to prevent concurrent withdrawal overdraw.
        provider = await self.provider_repo.get_by_id_for_update(ctx.provider_id)
        if provider is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
        held = await self.withdrawal_repo.sum_held_for_provider(ctx.provider_id)
        available = ledger.parse_money(provider.wallet_amount) - held
        if amount > available:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Amount exceeds available wallet balance",
            )

        method = None
        if payment_method_id is not None:
            method = await self.payment_method_repo.get_owned_by_id(ctx.provider_id, payment_method_id)
            if method is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Payment method not found",
                )

        return await self.withdrawal_repo.create_withdrawal(
            provider_id=ctx.provider_id,
            amount=float(ledger.format_provider_wallet(amount)),
            payment_method_id=str(payment_method_id) if payment_method_id else None,
            note=note,
            bank_name=method.bank_name if method else None,
            account_number=method.account_number if method else None,
            holder_name=method.holder_name if method else None,
            swift_code=method.swift_code if method else None,
            auto_commit=False,
        )

    async def cancel_pending_withdrawal(
        self, *, ctx: AuthContext, withdrawal_id: UUID
    ) -> WithdrawalHistory:
        """Cancel a provider's pending withdrawal request."""
        if ctx.provider_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")
        row = await self.withdrawal_repo.get_owned_entity(
            withdrawal_id, provider_id=ctx.provider_id
        )
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Withdrawal not found")
        if (row.payment_status or "").lower() != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending withdrawals can be cancelled",
            )
        return await self.withdrawal_repo.mark_cancelled(row)
