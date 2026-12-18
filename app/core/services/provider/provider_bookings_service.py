"""Unified service for provider booking reads, earnings, and lifecycle transitions."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.services.booking_notifications import notify_booking_event
from app.core.services.notification_service import NotificationService
from app.domain.booking import BookingDomain, MonthlyEarningsDomain
from app.domain.exceptions import (
    EntityNotFoundError,
    PermissionDeniedError,
    StateTransitionError,
    ValidationError,
)
from app.persistence.repositories.handyman_repo import HandymanRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.notification_repo import NotificationRepository

PROVIDER_TRANSITIONS = {
    "pending": {"accepted", "declined", "rejected"},
    "accepted": {"on_the_way", "on_going", "in_progress"},
    "on_the_way": {"on_going", "in_progress", "hold", "completed"},
    "on_going": {"hold", "completed"},
    "in_progress": {"hold", "completed"},
    "hold": {"on_the_way", "on_going", "in_progress"},
}

_STATUS_NOTIFICATION_COPY: dict[str, tuple[str, str]] = {
    "accepted": ("Booking Accepted", "Your booking for {service} has been accepted."),
    "declined": ("Booking Declined", "Your booking for {service} was declined."),
    "rejected": ("Booking Rejected", "Your booking for {service} was rejected."),
    "on_the_way": ("Provider On The Way", "Your provider is on the way for {service}."),
    "on_going": ("Service In Progress", "Your booking for {service} is now in progress."),
    "in_progress": ("Service In Progress", "Your booking for {service} is now in progress."),
    "hold": ("Booking On Hold", "Your booking for {service} has been put on hold."),
    "completed": ("Booking Completed", "Your booking for {service} has been completed."),
}


class ProviderBookingsService:
    def __init__(
        self,
        booking_repo: MobileBookingRepository,
        handyman_repo: HandymanRepository,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.booking_repo = booking_repo
        self.handyman_repo = handyman_repo
        self.notification_service = notification_service or NotificationService(
            NotificationRepository(booking_repo.session)
        )

    async def list_bookings(
        self,
        provider_id: UUID,
        status: str | None = None,
        is_upcoming: bool = False,
        is_completed: bool = False,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BookingDomain]:
        return await self.booking_repo.list_for_provider(
            provider_id=provider_id,
            status=status,
            is_upcoming=is_upcoming,
            is_completed=is_completed,
            include_archived=include_archived,
            limit=limit,
            offset=offset,
        )

    async def get_booking(self, provider_id: UUID, booking_id: UUID) -> BookingDomain:
        booking = await self.booking_repo.get_by_id_enriched(booking_id)
        if not booking:
            raise EntityNotFoundError("Booking", booking_id)
        if booking.provider_id != provider_id:
            raise PermissionDeniedError("You do not own this booking.")
        return booking

    async def get_monthly_earnings(
        self, provider_id: UUID, year: int | None = None
    ) -> list[MonthlyEarningsDomain]:
        return await self.booking_repo.get_monthly_earnings(provider_id=provider_id, year=year)

    async def _get_owned_booking(self, provider_id: UUID, booking_id: UUID) -> BookingDomain:
        booking = await self.booking_repo.get_by_id(booking_id)
        if not booking:
            raise EntityNotFoundError("Booking", booking_id)
        if booking.provider_id != provider_id:
            raise PermissionDeniedError("You do not own this booking.")
        return booking

    async def transition_status(
        self,
        provider_id: UUID,
        booking_id: UUID,
        new_status: str,
        reason: str | None = None,
        otp: str | None = None,
    ) -> BookingDomain:
        booking = await self._get_owned_booking(provider_id, booking_id)
        current_status = booking.status or "pending"
        target_status = new_status.lower().strip()

        allowed = PROVIDER_TRANSITIONS.get(current_status, set())
        if target_status not in allowed:
            raise StateTransitionError(
                current_status,
                target_status,
                f"Provider is not allowed to transition booking from '{current_status}' to '{target_status}'.",
            )

        now = datetime.now(timezone.utc)
        updates: dict[str, Any] = {"status": target_status}
        if reason:
            updates["reason"] = reason

        if target_status in {"on_the_way", "on_going", "in_progress"}:
            if current_status == "accepted":
                updates["start_time"] = now
            elif current_status == "hold":
                hold_records = list(booking.hold_time or [])
                if hold_records:
                    last_hold = dict(hold_records[-1])
                    last_hold["resumed_at"] = now.isoformat()
                    hold_records[-1] = last_hold
                    updates["hold_time"] = hold_records
        elif target_status == "hold":
            hold_records = list(booking.hold_time or [])
            hold_records.append({"held_at": now.isoformat(), "reason": reason})
            updates["hold_time"] = hold_records
        elif target_status == "completed":
            if booking.otp:
                if not otp or otp.strip() != booking.otp.strip():
                    raise ValidationError("Invalid or missing completion OTP.")
            updates["end_time"] = now
            updates["payment_status"] = "payment_completed"
            updates["payment_completed"] = True

        updated = await self.booking_repo.update_booking_fields(booking_id, updates)
        if not updated:
            raise EntityNotFoundError("Booking", booking_id)

        copy = _STATUS_NOTIFICATION_COPY.get(target_status)
        if copy and updated.customer_id:
            title, template = copy
            service_label = updated.service_name or "your booking"
            body = template.format(service=service_label)
            if reason and reason.strip() and target_status in {"declined", "rejected", "hold"}:
                body = f"{body} Reason: {reason.strip()}"
            await notify_booking_event(
                self.notification_service,
                booking_id=updated.id,
                customer_id=updated.customer_id,
                user_id=updated.customer_user_id,
                sender_id=updated.provider_user_id,
                recipient_role="customer",
                notif_type=f"booking_{target_status}",
                title=title,
                body=body,
                extra_data={"status": target_status},
            )
        return updated

    async def accept_booking(self, provider_id: UUID, booking_id: UUID) -> BookingDomain:
        return await self.transition_status(provider_id, booking_id, "accepted")

    async def decline_booking(
        self, provider_id: UUID, booking_id: UUID, reason: str | None = None
    ) -> BookingDomain:
        return await self.transition_status(provider_id, booking_id, "declined", reason=reason)

    async def assign_handyman(
        self, provider_id: UUID, booking_id: UUID, handyman_id: UUID
    ) -> BookingDomain:
        await self._get_owned_booking(provider_id, booking_id)
        hm = await self.handyman_repo.get_by_id(handyman_id)
        if not hm or hm.provider_id != provider_id:
            raise EntityNotFoundError("Handyman personnel", handyman_id)

        updated = await self.booking_repo.update_booking_fields(
            booking_id, {"handyman_id": handyman_id}
        )
        if not updated:
            raise EntityNotFoundError("Booking", booking_id)

        service_label = updated.service_name or "a booking"
        hm_name = " ".join(part for part in (hm.first_name, hm.last_name) if part).strip() or "a handyman"
        await notify_booking_event(
            self.notification_service,
            booking_id=updated.id,
            handyman_id=handyman_id,
            user_id=hm.user_id,
            sender_id=updated.provider_user_id,
            recipient_role="handyman",
            notif_type="booking_handyman_assigned",
            title="New Job Assigned",
            body=f"You have been assigned to {service_label}.",
        )
        if updated.customer_id:
            await notify_booking_event(
                self.notification_service,
                booking_id=updated.id,
                customer_id=updated.customer_id,
                user_id=updated.customer_user_id,
                sender_id=updated.provider_user_id,
                recipient_role="customer",
                notif_type="booking_handyman_assigned",
                title="Handyman Assigned",
                body=f"{hm_name} has been assigned to your booking for {service_label}.",
            )
        return updated

    async def verify_otp(self, booking_id: UUID, otp: str) -> bool:
        booking = await self.booking_repo.get_by_id(booking_id)
        if not booking:
            raise EntityNotFoundError("Booking", booking_id)
        if not booking.otp:
            return True
        return booking.otp.strip() == otp.strip()

    async def update_service_proof(
        self, provider_id: UUID, booking_id: UUID, proof_data: dict[str, Any]
    ) -> BookingDomain:
        await self._get_owned_booking(provider_id, booking_id)
        now = datetime.now(timezone.utc)
        updated = await self.booking_repo.update_booking_fields(
            booking_id,
            {
                "service_proof": proof_data,
                "service_proof_updated_at": now,
            },
        )
        if not updated:
            raise EntityNotFoundError("Booking", booking_id)
        return updated

    async def refund_on_decline(
        self, provider_id: UUID, booking_id: UUID
    ) -> dict[str, Any]:
        booking = await self._get_owned_booking(provider_id, booking_id)
        if not booking.customer_id:
            return {"status": "skipped", "message": "No customer ID associated with this booking."}

        if await self.booking_repo.has_refund_transaction(booking_id):
            return {
                "status": "already_refunded",
                "message": f"Refund for booking {booking_id} was already processed.",
            }

        escrow_amt = await self.booking_repo.get_escrow_amount(booking_id)
        if not escrow_amt or escrow_amt <= 0:
            if booking.payment_completed and booking.total_amount:
                escrow_amt = Decimal(str(booking.total_amount))
            else:
                return {
                    "status": "no_charge",
                    "message": "No paid escrow amount found for this booking.",
                }

        await self.booking_repo.credit_customer_wallet_refund(
            customer_id=booking.customer_id,
            customer_user_id=booking.customer_user_id,
            booking_id=booking_id,
            amount=escrow_amt,
            note=f"Refund for declined booking {booking_id}",
        )
        await notify_booking_event(
            self.notification_service,
            booking_id=booking_id,
            customer_id=booking.customer_id,
            user_id=booking.customer_user_id,
            sender_id=booking.provider_user_id,
            recipient_role="customer",
            notif_type="booking_refunded",
            title="Booking Refunded",
            body=f"Refund of {float(escrow_amt):.2f} ETB has been credited to your wallet.",
        )
        return {
            "status": "success",
            "refunded_amount": float(escrow_amt),
            "booking_id": str(booking_id),
        }
