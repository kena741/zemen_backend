"""Booking completion payouts to providers and cancellation/decline refunds."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import commission, ledger
from app.core.services.booking_notifications import notify_booking_event
from app.core.services.notification_service import NotificationService
from app.core.services.payment_service.pricing import (
    COMPLETABLE_BOOKING_STATUSES,
    REFUNDABLE_BOOKING_STATUSES,
    payout_note,
    provider_owns_booking,
    customer_owns_booking,
    refund_note,
)
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.notification_repo import NotificationRepository
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.repositories.provider_repo import ProviderRepository


class BookingSettlementService:
    """Handles booking completion payouts and customer refunds."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        booking_repo: MobileBookingRepository | None = None,
        payment_repo: PaymentRepository | None = None,
        customer_repo: CustomerRepository | None = None,
        provider_repo: ProviderRepository | None = None,
        app_settings_repo: AppSettingsRepository | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.db = db
        self.booking_repo = booking_repo or MobileBookingRepository(db)
        self.payment_repo = payment_repo or PaymentRepository(db)
        self.customer_repo = customer_repo or CustomerRepository(db)
        self.provider_repo = provider_repo or ProviderRepository(db)
        self.app_settings_repo = app_settings_repo or AppSettingsRepository(db)
        self.notification_service = notification_service or NotificationService(
            NotificationRepository(db)
        )

    async def get_commission_rule(self) -> dict | None:
        setting = await self.app_settings_repo.get_by_id("admin_commission")
        if setting is None or not isinstance(setting.data, dict):
            return None
        return setting.data

    async def complete_payout(self, *, ctx: AuthContext, booking_id: UUID) -> dict:
        """Credit net provider payout after admin commission and mark booking completed."""
        booking = await self.booking_repo.get_booking_entity(booking_id)
        if booking is None or not provider_owns_booking(booking, ctx):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        current = (booking.status or "").lower()
        note = payout_note(booking.id)
        existing = await ledger.find_existing(
            self.db, transaction_id=str(booking.id), kind="provider", note=note, is_credit=True
        )
        if current == "completed" and existing is not None:
            return {
                "booking_id": str(booking.id),
                "status": "completed",
                "created": False,
                "amount": existing.amount,
            }
        if current not in COMPLETABLE_BOOKING_STATUSES and current != "completed":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot complete booking in status '{booking.status}'",
            )

        gross = commission.booking_gross(booking)
        rule = await self.get_commission_rule()
        payout = commission.provider_net(gross, booking_commission=booking.admin_commission, rule=rule)
        if payout <= 0:
            booking.status = "completed"
            await self.booking_repo.flush_changes()
            customer_id = getattr(booking, "customer_id", None)
            if customer_id:
                await notify_booking_event(
                    self.notification_service,
                    booking_id=booking.id,
                    customer_id=customer_id,
                    recipient_role="customer",
                    notif_type="booking_completed",
                    title="Booking Completed",
                    body=f"Your booking for {getattr(booking, 'service_name', None) or 'service'} has been completed.",
                )
            return {"booking_id": str(booking.id), "status": "completed", "created": False, "amount": "0"}

        prov = await self.provider_repo.get_by_id(booking.provider_id)
        row, created = await ledger.apply_ledger(
            self.db,
            kind="provider",
            owner_id=booking.provider_id,
            user_id=prov.user_id if prov else None,
            amount=payout,
            is_credit=True,
            note=note,
            transaction_id=str(booking.id),
            payment_type=booking.payment_type or "wallet",
        )
        booking.status = "completed"
        await self.booking_repo.flush_changes()
        if created:
            service_label = getattr(booking, "service_name", None) or "booking"
            await notify_booking_event(
                self.notification_service,
                booking_id=booking.id,
                provider_id=booking.provider_id,
                user_id=prov.user_id if prov else None,
                recipient_role="provider",
                notif_type="booking_payout_credited",
                title="Booking Payout Credited",
                body=f"Payout of {payout:.2f} ETB credited for completed {service_label}.",
            )
            customer_id = getattr(booking, "customer_id", None)
            if customer_id:
                await notify_booking_event(
                    self.notification_service,
                    booking_id=booking.id,
                    customer_id=customer_id,
                    recipient_role="customer",
                    notif_type="booking_completed",
                    title="Booking Completed",
                    body=f"Your booking for {service_label} has been completed.",
                )
        return {
            "booking_id": str(booking.id),
            "status": "completed",
            "created": created,
            "amount": row.amount,
        }

    async def resolve_refund_amount(self, booking) -> Decimal:
        """Sum all completed payments for the booking, falling back to gross for legacy rows."""
        paid_sum = await self.payment_repo.sum_completed_for_booking(booking.id)
        return paid_sum if paid_sum > 0 else commission.booking_gross(booking)

    async def refund_booking(self, *, ctx: AuthContext, booking_id: UUID) -> dict:
        """Refund paid booking amounts to customer wallet and cancel completed Payment rows."""
        booking = await self.booking_repo.get_booking_entity(booking_id)
        if booking is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if not (customer_owns_booking(booking, ctx) or provider_owns_booking(booking, ctx)):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

        current = (booking.status or "").lower()
        if current not in REFUNDABLE_BOOKING_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot refund booking in status '{booking.status}'",
            )
        if booking.payment_completed is not True:
            return {"booking_id": str(booking.id), "created": False, "amount": "0", "reason": "unpaid"}

        customer_id = booking.customer_id
        if customer_id is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking has no customer")

        amount = await self.resolve_refund_amount(booking)
        if amount <= 0:
            return {"booking_id": str(booking.id), "created": False, "amount": "0", "reason": "zero"}

        cust = await self.customer_repo.get_by_id(customer_id)
        row, created = await ledger.apply_ledger(
            self.db,
            kind="customer",
            owner_id=customer_id,
            user_id=cust.user_id if cust else None,
            amount=amount,
            is_credit=True,
            note=refund_note(booking.id),
            transaction_id=str(booking.id),
            payment_type=booking.payment_type or "chapa",
        )
        await self.payment_repo.cancel_completed_for_booking(booking.id)
        booking.payment_status = "payment_cancelled"
        booking.payment_completed = False
        await self.booking_repo.flush_changes()
        if created:
            await notify_booking_event(
                self.notification_service,
                booking_id=booking.id,
                customer_id=customer_id,
                user_id=cust.user_id if cust else None,
                recipient_role="customer",
                notif_type="booking_refunded",
                title="Booking Refunded",
                body=f"Refund of {amount:.2f} ETB has been credited to your wallet.",
            )
        return {"booking_id": str(booking.id), "created": created, "amount": row.amount}
