"""Modular payment service package replacing legacy payment_writes."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services.chapa_client import ChapaHttp
from app.core.services.payment_service.booking_payments import BookingPaymentService
from app.core.services.payment_service.booking_settlement import BookingSettlementService
from app.core.services.payment_service.chapa_confirm import ChapaConfirmService
from app.core.services.payment_service.gateway_verification import GatewayVerificationService
from app.core.services.payment_service.pricing import (
    COMPLETABLE_BOOKING_STATUSES,
    REFUNDABLE_BOOKING_STATUSES,
    SERVICE_FEE_NOTE,
    WALLET_TOPUP_NOTE,
    calculate_booking_due,
    customer_owns_booking,
    infer_booking_phase,
    payout_note,
    provider_owns_booking,
    refund_note,
    resolve_wallet_payment_note,
    short_booking_code,
)
from app.core.services.payment_service.wallet_payments import WalletPaymentService
from app.domain.finance import WithdrawalDomain
from app.persistence.sqlalchemy.models import BookedService, WithdrawalHistory


class PaymentService:
    """Facade grouping booking payments, settlements, wallet payments, and gateway verification."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.booking_payments = BookingPaymentService(db)
        self.booking_settlement = BookingSettlementService(db)
        self.wallet_payments = WalletPaymentService(db)
        self.gateway_verification = GatewayVerificationService(
            db, booking_payments=self.booking_payments
        )

    async def resolve_booking_due(
        self,
        booking: BookedService,
        *,
        remaining_balance: bool = False,
        extra_payment: bool = False,
        full_obligation: Decimal | None = None,
    ) -> tuple[Decimal, Decimal | None]:
        return await self.booking_payments.resolve_due(
            booking,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            full_obligation=full_obligation,
        )

    async def apply_booking_payment(self, **kwargs) -> dict:
        return await self.booking_payments.apply_booking_payment(**kwargs)

    async def pay_booking_with_wallet(
        self,
        *,
        ctx: AuthContext,
        booking_id: UUID,
        extra_payment: bool = False,
        remaining_balance: bool = False,
        full_obligation: Decimal | None = None,
    ) -> dict:
        return await self.booking_payments.pay_with_wallet(
            ctx=ctx,
            booking_id=booking_id,
            extra_payment=extra_payment,
            remaining_balance=remaining_balance,
            full_obligation=full_obligation,
        )

    async def finalize_telebirr_booking_payment(
        self,
        *,
        ctx: AuthContext,
        booking_id: UUID,
        tx_ref: str,
        amount: Decimal,
        remaining_balance: bool = False,
        extra_payment: bool = False,
    ) -> dict:
        return await self.booking_payments.finalize_telebirr_payment(
            ctx=ctx,
            booking_id=booking_id,
            tx_ref=tx_ref,
            amount=amount,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
        )

    async def verify_and_apply(
        self,
        *,
        ctx: AuthContext,
        tx_ref: str,
        purpose: str,
        booking_id: UUID | None = None,
        remaining_balance: bool = False,
        extra_payment: bool = False,
        full_obligation: Decimal | None = None,
        http: ChapaHttp | None = None,
    ) -> dict:
        return await self.gateway_verification.verify_and_apply(
            ctx=ctx,
            tx_ref=tx_ref,
            purpose=purpose,
            booking_id=booking_id,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            full_obligation=full_obligation,
            http=http,
        )

    async def complete_booking_payout(self, *, ctx: AuthContext, booking_id: UUID) -> dict:
        return await self.booking_settlement.complete_payout(ctx=ctx, booking_id=booking_id)

    async def refund_booking(self, *, ctx: AuthContext, booking_id: UUID) -> dict:
        return await self.booking_settlement.refund_booking(ctx=ctx, booking_id=booking_id)

    async def credit_wallet_topup(
        self,
        *,
        user_id: UUID,
        tx_ref: str,
        amount: Decimal,
        account_type: str = "customer",
        payment_type: str = "telebirr",
    ) -> dict:
        return await self.wallet_payments.credit_topup(
            user_id=user_id,
            tx_ref=tx_ref,
            amount=amount,
            account_type=account_type,
            payment_type=payment_type,
        )

    async def request_withdrawal(
        self,
        *,
        ctx: AuthContext,
        amount: Decimal,
        payment_method_id: UUID | None,
        note: str | None,
    ) -> WithdrawalDomain:
        return await self.wallet_payments.request_withdrawal(
            ctx=ctx,
            amount=amount,
            payment_method_id=payment_method_id,
            note=note,
        )

    async def cancel_pending_withdrawal(
        self, *, ctx: AuthContext, withdrawal_id: UUID
    ) -> WithdrawalHistory:
        return await self.wallet_payments.cancel_pending_withdrawal(
            ctx=ctx, withdrawal_id=withdrawal_id
        )


__all__ = [
    "COMPLETABLE_BOOKING_STATUSES",
    "REFUNDABLE_BOOKING_STATUSES",
    "SERVICE_FEE_NOTE",
    "WALLET_TOPUP_NOTE",
    "BookingPaymentService",
    "BookingSettlementService",
    "ChapaConfirmService",
    "GatewayVerificationService",
    "PaymentService",
    "WalletPaymentService",
    "calculate_booking_due",
    "customer_owns_booking",
    "infer_booking_phase",
    "payout_note",
    "provider_owns_booking",
    "refund_note",
    "resolve_wallet_payment_note",
    "short_booking_code",
]
