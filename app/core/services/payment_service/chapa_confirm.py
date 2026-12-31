"""Confirm a Chapa payment from its `tx_ref` alone.

Shared by the return page, the webhook and the app, so each one verifies with
Chapa and applies the payment at most once.
"""

from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import chapa_client, ledger
from app.core.services.chapa_client import ChapaHttp, ChapaVerifyResult
from app.core.services.payment_service.booking_payments import BookingPaymentService
from app.core.services.payment_service.pricing import WALLET_TOPUP_NOTE, infer_booking_phase
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.sqlalchemy.models import Payment

# `payments.payment_method` of a wallet top-up, which has no booking.
WALLET_TOPUP_METHOD = "wallet_topup"

_SERVER_REF_TAGS = ("-init-", "-rem-", "-ext-")


class ChapaConfirmService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.payment_repo = PaymentRepository(db)
        self.customer_repo = CustomerRepository(db)
        self.booking_payments = BookingPaymentService(db)

    async def confirm(
        self,
        tx_ref: str,
        *,
        ctx: AuthContext | None = None,
        remaining_balance: bool = False,
        extra_payment: bool = False,
        http: ChapaHttp | None = None,
    ) -> dict:
        """Verify with Chapa and settle the payment opened under `tx_ref`.

        `ctx` restricts the call to the payment's owner; the webhook and return
        page have no user and rely on Chapa's verification.
        """
        pay = await self.payment_repo.get_by_provider_ref(tx_ref)
        if pay is None or (ctx is not None and pay.customer_id != ctx.customer_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
        if pay.status == "payment_completed":
            return self._result(pay, created=False)

        chapa = await chapa_client.verify_tx_ref(pay.provider_ref, http=http)

        # The return page, webhook and app often arrive together: let one settle.
        await self.payment_repo.lock(pay)
        if pay.status == "payment_completed":
            return self._result(pay, created=False)
        self._check_paid(pay, chapa)

        if pay.payment_method == WALLET_TOPUP_METHOD:
            return await self._settle_topup(pay)
        return await self._settle_booking(
            pay, remaining_balance=remaining_balance, extra_payment=extra_payment
        )

    @staticmethod
    def _check_paid(pay: Payment, chapa: ChapaVerifyResult) -> None:
        if chapa.tx_ref != pay.provider_ref:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tx_ref mismatch")
        if chapa.currency.upper() != (pay.currency or "ETB").upper():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Currency mismatch")
        if chapa.amount + Decimal("0.01") < pay.amount:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Paid amount is less than the amount due",
            )

    @staticmethod
    def _result(pay: Payment, *, created: bool) -> dict:
        is_topup = pay.payment_method == WALLET_TOPUP_METHOD
        result = {
            "status": "success",
            "purpose": "wallet" if is_topup else "booking",
            "tx_ref": pay.provider_ref,
            "amount": str(pay.amount),
            "created": created,
        }
        if pay.booking_id is not None:
            result["booking_id"] = str(pay.booking_id)
        return result

    async def _settle_topup(self, pay: Payment) -> dict:
        customer = await self.customer_repo.get_by_id(pay.customer_id)
        if customer is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
        _, created = await ledger.apply_ledger(
            self.db,
            kind="customer",
            owner_id=customer.id,
            user_id=customer.user_id,
            amount=pay.amount,
            is_credit=True,
            note=WALLET_TOPUP_NOTE,
            transaction_id=pay.provider_ref,
            payment_type="chapa",
        )
        await self.payment_repo.mark_pending_as_completed(
            pay,
            amount=pay.amount,
            currency=pay.currency or "ETB",
            payment_method=WALLET_TOPUP_METHOD,
            provider="chapa",
        )
        return self._result(pay, created=created)

    async def _settle_booking(
        self, pay: Payment, *, remaining_balance: bool, extra_payment: bool
    ) -> dict:
        booking = (
            await self.booking_payments.booking_repo.get_booking_entity(pay.booking_id)
            if pay.booking_id is not None
            else None
        )
        if booking is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        # References made by the server already say what the payment was for.
        if any(tag in pay.provider_ref for tag in _SERVER_REF_TAGS):
            remaining_balance = extra_payment = False
        remaining_balance, extra_payment = infer_booking_phase(
            booking,
            pay.provider_ref,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
        )
        # Record the booking amount, not the Chapa total, which can include the fee.
        return await self.booking_payments.apply_booking_payment(
            booking=booking,
            customer_id=pay.customer_id,
            tx_ref=pay.provider_ref,
            paid_amount=pay.amount,
            currency=pay.currency or "ETB",
            payment_method="chapa",
            provider="chapa",
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            enforce_expected=True,
        )
