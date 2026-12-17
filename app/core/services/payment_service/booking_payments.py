"""Booking payment orchestration across Chapa, Telebirr, and customer wallets."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import ledger
from app.core.services.booking_notifications import notify_booking_event
from app.core.services.notification_service import NotificationService
from app.core.services.payment_service.pricing import (
    calculate_booking_due,
    customer_owns_booking,
    infer_booking_phase,
    resolve_full_obligation,
    resolve_wallet_payment_note,
)
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.notification_repo import NotificationRepository
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.sqlalchemy.models import BookedService, Payment


class BookingPaymentService:
    """Handles booking payment due calculation, gateway fulfillment, and wallet debits."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        booking_repo: MobileBookingRepository | None = None,
        payment_repo: PaymentRepository | None = None,
        customer_repo: CustomerRepository | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.db = db
        self.booking_repo = booking_repo or MobileBookingRepository(db)
        self.payment_repo = payment_repo or PaymentRepository(db)
        self.customer_repo = customer_repo or CustomerRepository(db)
        self.notification_service = notification_service or NotificationService(
            NotificationRepository(db)
        )

    async def _notify_booking_payment(
        self,
        *,
        booking: BookedService,
        customer_id: UUID | None,
        paid_amount: Decimal,
        currency: str,
        payment_method: str,
        remaining_balance: bool,
        extra_payment: bool,
        is_initial_prepaid: bool = False,
    ) -> None:
        service_label = getattr(booking, "service_name", None) or "your booking"
        provider_id = getattr(booking, "provider_id", None)
        phase = "extra_charge" if extra_payment else ("remaining_balance" if remaining_balance else "initial")
        amount_str = f"{paid_amount:.2f} {currency or 'ETB'}"
        extra = {"payment_method": payment_method, "phase": phase, "amount": str(paid_amount)}

        if provider_id is not None:
            if is_initial_prepaid:
                await notify_booking_event(
                    self.notification_service,
                    booking_id=booking.id,
                    provider_id=provider_id,
                    recipient_role="provider",
                    notif_type="booking_created",
                    title="New Booking Request",
                    body=f"New paid booking received for {service_label} ({amount_str}).",
                    extra_data={**extra, "paid": True},
                )
            else:
                await notify_booking_event(
                    self.notification_service,
                    booking_id=booking.id,
                    provider_id=provider_id,
                    recipient_role="provider",
                    notif_type="booking_payment_received",
                    title="Booking Payment Received",
                    body=f"Payment of {amount_str} received for {service_label}.",
                    extra_data=extra,
                )
        if customer_id is not None:
            await notify_booking_event(
                self.notification_service,
                booking_id=booking.id,
                customer_id=customer_id,
                recipient_role="customer",
                notif_type="booking_payment_confirmed",
                title="Payment Confirmed",
                body=f"Your payment of {amount_str} for {service_label} is confirmed.",
                extra_data=extra,
            )

    async def get_owned_booking(self, booking_id: UUID, ctx: AuthContext) -> BookedService:
        """Load a booking ORM entity and enforce customer ownership."""
        booking = await self.booking_repo.get_booking_entity(booking_id)
        if booking is None or not customer_owns_booking(booking, ctx):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        return booking

    async def resolve_due(
        self,
        booking: BookedService,
        *,
        remaining_balance: bool = False,
        extra_payment: bool = False,
        full_obligation: Decimal | None = None,
    ) -> tuple[Decimal, Decimal | None]:
        """Compute expected due amount, summing completed payments when settling remaining balance."""
        paid_override: Decimal | None = None
        if remaining_balance:
            paid_sum = await self.payment_repo.sum_completed_for_booking(booking.id)
            if paid_sum > 0:
                paid_override = paid_sum
        return calculate_booking_due(
            booking,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            full_obligation=full_obligation,
            paid_override=paid_override,
        )

    def ensure_payable_ref(
        self,
        booking: BookedService,
        existing_pay: Payment | None,
        *,
        is_top_up: bool,
    ) -> dict | None:
        """Guard against cross-booking tx_ref reuse and duplicate initial payments."""
        if existing_pay is not None and existing_pay.booking_id != booking.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tx_ref already used")
        if existing_pay is not None and existing_pay.status == "payment_completed":
            return {
                "status": "success",
                "purpose": "booking",
                "tx_ref": existing_pay.provider_ref,
                "booking_id": str(booking.id),
                "amount": str(existing_pay.amount),
                "created": False,
            }
        if booking.payment_completed is True and not is_top_up:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking already paid")
        return None

    def apply_paid_booking_state(
        self,
        booking: BookedService,
        *,
        paid_amount: Decimal,
        payment_method: str,
        remaining_balance: bool,
        extra_payment: bool,
        resolved_full: Decimal | None,
    ) -> None:
        """Update BookedService payment flags and phase-specific status or total."""
        booking.payment_completed = True
        booking.payment_status = "payment_completed"
        booking.payment_type = payment_method
        booking.next_cycle_due = False
        if extra_payment:
            booking.status = "pending_approval"
            return
        if remaining_balance:
            full = resolved_full if resolved_full and resolved_full > 0 else resolve_full_obligation(booking)
            booking.total_amount = full if full and full > 0 else paid_amount
            return
        if booking.total_amount is None or Decimal(booking.total_amount) <= 0:
            booking.total_amount = paid_amount

    async def record_completed_payment(
        self,
        *,
        booking_id: UUID,
        customer_id: UUID,
        existing_pay: Payment | None,
        tx_ref: str,
        paid_amount: Decimal,
        currency: str,
        payment_method: str,
        provider: str,
    ) -> Payment:
        """Transition a pending Payment or insert a completed one, then cancel stale attempts."""
        if existing_pay is not None:
            pay_row = await self.payment_repo.mark_pending_as_completed(
                existing_pay,
                amount=paid_amount,
                currency=currency or "ETB",
                payment_method=payment_method,
                provider=provider,
            )
        else:
            pay_row = await self.payment_repo.create_completed(
                booking_id=booking_id,
                customer_id=customer_id,
                amount=paid_amount,
                provider_ref=tx_ref,
                payment_method=payment_method,
                provider=provider,
                currency=currency or "ETB",
            )
        # Cancel abandoned checkout attempts once one payment succeeds.
        if getattr(pay_row, "id", None) is not None:
            await self.payment_repo.cancel_other_pending_for_booking(
                booking_id,
                keep_payment_id=pay_row.id,
            )
        return pay_row

    async def apply_booking_payment(
        self,
        *,
        booking: BookedService,
        customer_id: UUID | None,
        tx_ref: str,
        paid_amount: Decimal,
        currency: str = "ETB",
        payment_method: str,
        provider: str,
        remaining_balance: bool = False,
        extra_payment: bool = False,
        full_obligation: Decimal | None = None,
        enforce_expected: bool = True,
    ) -> dict:
        """Idempotently fulfill a booking payment for Chapa/Telebirr verification or webhooks."""
        existing_pay = await self.payment_repo.get_by_provider_ref(tx_ref)
        idempotent_reply = self.ensure_payable_ref(
            booking,
            existing_pay,
            is_top_up=(remaining_balance or extra_payment),
        )
        if idempotent_reply is not None:
            return idempotent_reply

        expected, resolved_full = await self.resolve_due(
            booking,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            full_obligation=full_obligation,
        )
        # Allow 1-cent tolerance for floating/rounded gateway amounts.
        if enforce_expected and expected > 0 and paid_amount + Decimal("0.01") < expected:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Paid amount is less than booking total",
            )

        resolved_customer_id = booking.customer_id or customer_id
        if existing_pay is None and resolved_customer_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Customer not resolved for booking payment",
            )

        was_previously_paid = bool(booking.payment_completed)
        is_post_job = bool(
            getattr(booking, "post_job", False) or getattr(booking, "post_job_payment", False)
        )
        self.apply_paid_booking_state(
            booking,
            paid_amount=paid_amount,
            payment_method=payment_method,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            resolved_full=resolved_full,
        )
        await self.record_completed_payment(
            booking_id=booking.id,
            customer_id=resolved_customer_id,  # type: ignore[arg-type]
            existing_pay=existing_pay,
            tx_ref=tx_ref,
            paid_amount=paid_amount,
            currency=currency,
            payment_method=payment_method,
            provider=provider,
        )
        await self.booking_repo.flush_changes()
        await self._notify_booking_payment(
            booking=booking,
            customer_id=resolved_customer_id,
            paid_amount=paid_amount,
            currency=currency,
            payment_method=payment_method,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            is_initial_prepaid=(
                not was_previously_paid
                and not remaining_balance
                and not extra_payment
                and not is_post_job
            ),
        )
        return {
            "status": "success",
            "purpose": "booking",
            "tx_ref": tx_ref,
            "booking_id": str(booking.id),
            "amount": str(paid_amount),
            "created": True,
        }

    async def pay_with_wallet(
        self,
        *,
        ctx: AuthContext,
        booking_id: UUID,
        extra_payment: bool = False,
        remaining_balance: bool = False,
        full_obligation: Decimal | None = None,
    ) -> dict:
        """Debit customer wallet and record a completed wallet Payment for a booking."""
        booking = await self.get_owned_booking(booking_id, ctx)
        customer_id = booking.customer_id or ctx.customer_id
        if customer_id is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        customer = await self.customer_repo.get_by_id(customer_id)
        if customer is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        if booking.payment_completed is True and not extra_payment and not remaining_balance:
            return {
                "ok": True,
                "bookingId": str(booking.id),
                "newBalance": float(ledger.parse_money(customer.wallet_amount)),
                "amount": "0",
                "created": False,
            }

        amount, resolved_full = await self.resolve_due(
            booking,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            full_obligation=full_obligation,
        )
        balance = ledger.parse_money(customer.wallet_amount)
        if amount > 0 and amount > balance:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Wallet amount insufficient.",
            )

        created = False
        if amount > 0:
            ledger_row, created = await ledger.apply_ledger(
                self.db,
                kind="customer",
                owner_id=customer_id,
                user_id=ctx.user_id,
                amount=amount,
                is_credit=False,
                note=resolve_wallet_payment_note(
                    remaining_balance=remaining_balance,
                    extra_payment=extra_payment,
                ),
                transaction_id=str(booking.id),
                payment_type="wallet",
            )
            await self.record_completed_payment(
                booking_id=booking.id,
                customer_id=customer_id,
                existing_pay=None,
                tx_ref=f"wallet:{ledger_row.id}",
                paid_amount=amount,
                currency="ETB",
                payment_method="wallet",
                provider="wallet",
            )

        was_previously_paid = bool(booking.payment_completed)
        is_post_job = bool(
            getattr(booking, "post_job", False) or getattr(booking, "post_job_payment", False)
        )
        self.apply_paid_booking_state(
            booking,
            paid_amount=amount,
            payment_method="wallet",
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            resolved_full=resolved_full,
        )
        await self.booking_repo.flush_changes()

        updated_customer = await self.customer_repo.get_by_id(customer_id)
        if updated_customer is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        await self._notify_booking_payment(
            booking=booking,
            customer_id=customer_id,
            paid_amount=amount,
            currency="ETB",
            payment_method="wallet",
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
            is_initial_prepaid=(
                not was_previously_paid
                and not remaining_balance
                and not extra_payment
                and not is_post_job
            ),
        )
        return {
            "ok": True,
            "bookingId": str(booking.id),
            "newBalance": float(ledger.parse_money(updated_customer.wallet_amount)),
            "amount": ledger.format_provider_wallet(amount),
            "created": created,
        }

    async def finalize_telebirr_payment(
        self,
        *,
        ctx: AuthContext,
        booking_id: UUID,
        tx_ref: str,
        amount: Decimal,
        remaining_balance: bool = False,
        extra_payment: bool = False,
    ) -> dict:
        """Record a Telebirr gateway booking payment without touching customer wallet balance."""
        booking = await self.get_owned_booking(booking_id, ctx)
        rem, ext = infer_booking_phase(
            booking,
            tx_ref,
            remaining_balance=remaining_balance,
            extra_payment=extra_payment,
        )
        paid_amount = amount if amount > 0 else Decimal("0")
        return await self.apply_booking_payment(
            booking=booking,
            customer_id=ctx.customer_id,
            tx_ref=tx_ref,
            paid_amount=paid_amount,
            currency="ETB",
            payment_method="telebirr",
            provider="telebirr",
            remaining_balance=rem,
            extra_payment=ext,
            enforce_expected=False,
        )
