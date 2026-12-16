"""Chapa transaction verification and purpose-based fulfillment dispatch."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import chapa_client, ledger
from app.core.services.chapa_client import ChapaHttp, ChapaVerifyResult
from app.core.services.payment_service.booking_payments import BookingPaymentService
from app.core.services.payment_service.chapa_confirm import (
    WALLET_TOPUP_METHOD,
    ChapaConfirmService,
)
from app.core.services.payment_service.pricing import WALLET_TOPUP_NOTE, infer_booking_phase
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.repositories.provider_repo import ProviderRepository


class GatewayVerificationService:
    """Verifies Chapa tx_ref with gateway and dispatches fulfillment by purpose."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        payment_repo: PaymentRepository | None = None,
        customer_repo: CustomerRepository | None = None,
        provider_repo: ProviderRepository | None = None,
        booking_payments: BookingPaymentService | None = None,
    ) -> None:
        self.db = db
        self.payment_repo = payment_repo or PaymentRepository(db)
        self.customer_repo = customer_repo or CustomerRepository(db)
        self.provider_repo = provider_repo or ProviderRepository(db)
        self.booking_payments = booking_payments or BookingPaymentService(db)

    async def verify_wallet_topup(self, *, ctx: AuthContext, chapa: ChapaVerifyResult) -> dict:
        """Credit customer wallet after verifying a Chapa top-up tx_ref."""
        existing_pay = await self.payment_repo.get_by_provider_ref(chapa.tx_ref)
        if existing_pay is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tx_ref already used")
        if ctx.customer_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile required")

        customer = await self.customer_repo.get_by_id(ctx.customer_id)
        if customer is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        row, created = await ledger.apply_ledger(
            self.db,
            kind="customer",
            owner_id=customer.id,
            user_id=customer.user_id or ctx.user_id,
            amount=chapa.amount,
            is_credit=True,
            note=WALLET_TOPUP_NOTE,
            transaction_id=chapa.tx_ref,
            payment_type="chapa",
        )
        return {
            "status": "success",
            "purpose": "wallet",
            "tx_ref": chapa.tx_ref,
            "amount": str(chapa.amount),
            "created": created,
            "id": str(row.id),
        }

    async def verify_booking_payment(
        self,
        *,
        ctx: AuthContext,
        chapa: ChapaVerifyResult,
        booking_id: UUID | None,
        remaining_balance: bool,
        extra_payment: bool,
        full_obligation: Decimal | None,
    ) -> dict:
        """Apply a verified Chapa booking payment (initial, remaining balance, or extra charge)."""
        if booking_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="bookingId is required")
        booking = await self.booking_payments.get_owned_booking(booking_id, ctx)
        rem, ext = infer_booking_phase(
            booking,
            chapa.tx_ref,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
        )
        return await self.booking_payments.apply_booking_payment(
            booking=booking,
            customer_id=ctx.customer_id,
            tx_ref=chapa.tx_ref,
            paid_amount=chapa.amount,
            currency=chapa.currency or "ETB",
            payment_method="chapa",
            provider="chapa",
            remaining_balance=rem,
            extra_payment=ext,
            full_obligation=full_obligation,
            enforce_expected=True,
        )

    async def verify_provider_activation(self, *, ctx: AuthContext, chapa: ChapaVerifyResult) -> dict:
        """Mark provider activation paid after Chapa verification."""
        if ctx.provider_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")

        # Lock provider row to avoid racing activation callbacks.
        provider = await self.provider_repo.get_by_id_for_update(ctx.provider_id)
        if provider is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
        if provider.activation_tx_ref and provider.activation_tx_ref != chapa.tx_ref:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activation already paid")

        await self.provider_repo.update_provider(
            provider.id,
            {
                "activation_paid": True,
                "activation_paid_at": provider.activation_paid_at or datetime.now(UTC),
                "activation_tx_ref": chapa.tx_ref,
                "service_tier_max": max(1, provider.service_tier_max or 1),
            },
        )
        return {
            "status": "success",
            "purpose": "activation",
            "tx_ref": chapa.tx_ref,
            "provider_id": str(provider.id),
        }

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
        """Verify Chapa transaction and fulfill wallet, booking, or activation."""
        purpose_clean = (purpose or "").strip().lower()
        if purpose_clean not in {"wallet", "booking", "activation", "tier", "featured", "job"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid purpose")

        if purpose_clean in {"wallet", "booking"}:
            pay = await self.payment_repo.get_by_provider_ref(tx_ref)
            # Payments opened through /chapa/initialize settle from their own row.
            if pay is not None and (
                pay.payment_method == WALLET_TOPUP_METHOD
                if purpose_clean == "wallet"
                else booking_id is not None and pay.booking_id == booking_id
            ):
                return await ChapaConfirmService(self.db).confirm(
                    tx_ref,
                    ctx=ctx,
                    remaining_balance=remaining_balance,
                    extra_payment=extra_payment,
                    http=http,
                )

        chapa = await chapa_client.verify_tx_ref(tx_ref, http=http)
        if purpose_clean == "wallet":
            return await self.verify_wallet_topup(ctx=ctx, chapa=chapa)
        if purpose_clean == "booking":
            return await self.verify_booking_payment(
                ctx=ctx,
                chapa=chapa,
                booking_id=booking_id,
                remaining_balance=remaining_balance,
                extra_payment=extra_payment,
                full_obligation=full_obligation,
            )
        if purpose_clean == "activation":
            return await self.verify_provider_activation(ctx=ctx, chapa=chapa)

        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=f"{purpose_clean} verification is handled by its dedicated endpoint",
        )
