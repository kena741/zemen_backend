"""Unified service for customer booking reads, creation, cancellation, deletion, and wallet payment."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.core.security.deps import AuthContext
from app.core.services.booking_notifications import notify_booking_event
from app.core.services.notification_service import NotificationService
from app.core.services.payment_service import PaymentService
from app.core.services.customer.booking_pricing import (
    BookingPriceBreakdown,
    build_service_details_snapshot,
    calculate_booking_breakdown,
    compute_recurring_period,
)
from app.domain.booking import BookingDomain
from app.domain.catalog import ServiceDomain
from app.domain.exceptions import (
    EntityNotFoundError,
    PermissionDeniedError,
    StateTransitionError,
    ValidationError,
)
from app.domain.provider import ProviderDomain
from app.persistence.repositories.coupon_repo import CouponRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.notification_repo import NotificationRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_repo import ServiceRepository
from app.persistence.repositories.tax_repo import CountryTaxRepository

CUSTOMER_TRANSITIONS = {
    "pending": {"cancelled"},
    "accepted": {"cancelled", "completed"},
    "on_going": {"completed"},
    "on_the_way": {"completed"},
    "in_progress": {"completed"},
    "hold": {"completed"},
    "pending_approval": {"completed"},
}


def _primary_service_image(images: list[dict | str] | None) -> str | None:
    if not images:
        return None
    first = images[0]
    if isinstance(first, dict):
        url = first.get("url")
        return str(url) if url else None
    return str(first) if first else None


class CustomerBookingsService:
    """Service managing customer-owned booking operations."""

    def __init__(
        self,
        booking_repo: MobileBookingRepository,
        service_repo: ServiceRepository | None = None,
        coupon_repo: CouponRepository | None = None,
        tax_repo: CountryTaxRepository | None = None,
        provider_repo: ProviderRepository | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.booking_repo = booking_repo
        self.service_repo = service_repo or ServiceRepository(booking_repo.session)
        self.coupon_repo = coupon_repo or CouponRepository(booking_repo.session)
        self.tax_repo = tax_repo or CountryTaxRepository(booking_repo.session)
        self.provider_repo = provider_repo or ProviderRepository(booking_repo.session)
        self.notification_service = notification_service or NotificationService(
            NotificationRepository(booking_repo.session)
        )

    async def list_bookings(
        self,
        customer_id: UUID,
        status: str | None = None,
        is_upcoming: bool = False,
        is_completed: bool = False,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BookingDomain]:
        return await self.booking_repo.list_for_customer(
            customer_id=customer_id,
            status=status,
            is_upcoming=is_upcoming,
            is_completed=is_completed,
            include_archived=include_archived,
            limit=limit,
            offset=offset,
        )

    async def get_booking(self, customer_id: UUID, booking_id: UUID) -> BookingDomain:
        booking = await self.booking_repo.get_by_id_enriched(booking_id)
        if not booking:
            raise EntityNotFoundError("Booking", booking_id)
        if booking.customer_id != customer_id:
            raise PermissionDeniedError("You do not own this booking.")
        return booking

    async def _load_bookable_service(self, service_id: UUID) -> ServiceDomain:
        service = await self.service_repo.get_by_id(service_id)
        if not service:
            raise EntityNotFoundError("Service", service_id)
        if (
            service.is_archived
            or not service.active
            or not service.status
            or not service.approved
            or not service.provider_id
        ):
            raise ValidationError("This service is currently unavailable for booking.")
        return service

    async def _validate_provider_eligible(self, provider_id: UUID) -> ProviderDomain:
        provider = await self.provider_repo.get_by_id(provider_id)
        if (
            not provider
            or not provider.active
            or provider.archived_at is not None
            or not provider.activation_paid
        ):
            raise ValidationError("The provider for this service is currently unavailable.")
        return provider

    @staticmethod
    def _validate_schedule_and_location(
        booking_date: datetime, booking_address: Any, now: datetime
    ) -> datetime:
        normalized_date = (
            booking_date.replace(tzinfo=timezone.utc)
            if booking_date.tzinfo is None
            else booking_date.astimezone(timezone.utc)
        )
        if normalized_date < now - timedelta(minutes=5):
            raise ValidationError("booking_date cannot be in the past.")
        if not isinstance(booking_address, dict) or not booking_address:
            raise ValidationError("booking_address is required.")
        return normalized_date

    @staticmethod
    def _build_booking_payload(
        *,
        customer_id: UUID,
        service: ServiceDomain,
        quantity: int,
        booking_date: datetime,
        booking_address: dict[str, Any],
        payload: dict[str, Any],
        breakdown: BookingPriceBreakdown,
    ) -> dict[str, Any]:
        period_start, period_end = compute_recurring_period(
            service.pricing_type,
            service.billing_interval,
            service.billing_interval_count,
            booking_date,
        )
        service_details = build_service_details_snapshot(service, breakdown)
        is_post_job = bool(payload.get("post_job") or payload.get("post_job_payment") or False)
        return {
            "id": uuid4(),
            "customer_id": customer_id,
            "provider_id": service.provider_id,
            "service_id": service.id,
            "service_name": service.service_name,
            "service_image": _primary_service_image(service.service_image),
            "price": breakdown.unit_price,
            "discount": breakdown.discount_str,
            "sub_total": breakdown.sub_total,
            "tax_list": breakdown.tax_list,
            "total_amount": breakdown.due_now,
            "quantity": quantity,
            "booking_date": booking_date,
            "booking_address": booking_address,
            "description": payload.get("description"),
            "coupon": breakdown.coupon_code,
            "payment_type": payload.get("payment_type"),
            "service_details": service_details,
            "current_period_start": period_start,
            "current_period_end": period_end,
            "otp": f"{random.randint(100000, 999999)}",
            "status": "pending",
            "payment_status": "pending_payment",
            "payment_completed": False,
            "pre_payment_extra_charge_payment": False,
            "post_job": is_post_job,
            "post_job_payment": is_post_job,
            "provider_myself": False,
            "is_archived": False,
            "next_cycle_due": False,
        }

    async def create_booking(
        self, customer_id: UUID, payload: dict[str, Any]
    ) -> BookingDomain:
        """Create a booking validating service, provider, schedule, and server-side pricing."""
        now = datetime.now(timezone.utc)
        service = await self._load_bookable_service(payload["service_id"])
        assert service.provider_id is not None
        await self._validate_provider_eligible(service.provider_id)

        quantity = int(payload.get("quantity") or 1)
        if quantity < 1:
            raise ValidationError("quantity must be at least 1.")

        booking_address = payload.get("booking_address")
        booking_date = self._validate_schedule_and_location(
            payload["booking_date"], booking_address, now
        )
        assert isinstance(booking_address, dict)

        breakdown = await calculate_booking_breakdown(
            service=service,
            quantity=quantity,
            coupon_code=payload.get("coupon"),
            booking_address=booking_address,
            coupon_repo=self.coupon_repo,
            tax_repo=self.tax_repo,
            now=now,
        )
        booking_data = self._build_booking_payload(
            customer_id=customer_id,
            service=service,
            quantity=quantity,
            booking_date=booking_date,
            booking_address=booking_address,
            payload=payload,
            breakdown=breakdown,
        )
        created = await self.booking_repo.upsert_booking(booking_data)
        service_label = created.service_name or service.service_name or "your service"
        if created.post_job or created.post_job_payment:
            await notify_booking_event(
                self.notification_service,
                booking_id=created.id,
                provider_id=created.provider_id,
                user_id=created.provider_user_id,
                sender_id=created.customer_user_id,
                recipient_role="provider",
                notif_type="booking_created",
                title="New Booking Request",
                body=f"New booking received for {service_label}.",
            )
        return created

    async def _get_owned_booking_for_transition(
        self,
        customer_id: UUID,
        booking_id: UUID,
        target_status: str,
    ) -> BookingDomain:
        booking = await self.booking_repo.get_by_id(booking_id)
        if not booking:
            raise EntityNotFoundError("Booking", booking_id)
        if booking.customer_id != customer_id:
            raise PermissionDeniedError("You do not own this booking.")

        current_status = (booking.status or "pending").lower().strip()
        allowed = CUSTOMER_TRANSITIONS.get(current_status, set())
        if target_status not in allowed:
            raise StateTransitionError(
                current_status,
                target_status,
                f"Customer is not allowed to transition booking from '{current_status}' to '{target_status}'.",
            )
        return booking

    async def cancel_booking(
        self,
        customer_id: UUID,
        booking_id: UUID,
        reason: str | None = None,
    ) -> BookingDomain:
        booking = await self._get_owned_booking_for_transition(
            customer_id, booking_id, "cancelled"
        )

        updates: dict[str, Any] = {"status": "cancelled"}
        if reason:
            updates["reason"] = reason

        updated = await self.booking_repo.update_booking_fields(booking_id, updates)
        if not updated:
            raise EntityNotFoundError("Booking", booking_id)

        await self.booking_repo.cancel_pending_offers(
            booking_id=booking_id,
            customer_id=customer_id,
            service_id=booking.service_id,
        )
        service_label = updated.service_name or "your service"
        cancel_body = f"Booking for {service_label} was cancelled by the customer."
        if reason and reason.strip():
            cancel_body = f"{cancel_body} Reason: {reason.strip()}"
        await notify_booking_event(
            self.notification_service,
            booking_id=updated.id,
            provider_id=updated.provider_id,
            user_id=updated.provider_user_id,
            sender_id=updated.customer_user_id,
            recipient_role="provider",
            notif_type="booking_cancelled",
            title="Booking Cancelled",
            body=cancel_body,
        )
        return updated

    async def complete_booking(
        self,
        customer_id: UUID,
        booking_id: UUID,
    ) -> BookingDomain:
        """Mark a customer-owned active booking as completed without altering payment flags."""
        await self._get_owned_booking_for_transition(
            customer_id, booking_id, "completed"
        )

        updated = await self.booking_repo.update_booking_fields(
            booking_id,
            {"status": "completed", "end_time": datetime.now(timezone.utc)},
        )
        if not updated:
            raise EntityNotFoundError("Booking", booking_id)
        service_label = updated.service_name or "your service"
        await notify_booking_event(
            self.notification_service,
            booking_id=updated.id,
            provider_id=updated.provider_id,
            user_id=updated.provider_user_id,
            sender_id=updated.customer_user_id,
            recipient_role="provider",
            notif_type="booking_completed",
            title="Booking Completed",
            body=f"Customer marked booking for {service_label} as completed.",
        )
        return updated

    async def delete_unpaid_pending(self, customer_id: UUID, booking_id: UUID) -> None:
        deleted = await self.booking_repo.delete_unpaid_pending(booking_id, customer_id)
        if not deleted:
            raise EntityNotFoundError("Unpaid pending booking", booking_id)

    async def pay_with_wallet(
        self,
        ctx: AuthContext,
        booking_id: UUID,
        *,
        extra_payment: bool = False,
        remaining_balance: bool = False,
        full_obligation: Decimal | None = None,
    ) -> dict[str, Any]:
        return await PaymentService(self.booking_repo.session).pay_booking_with_wallet(
            ctx=ctx,
            booking_id=booking_id,
            extra_payment=extra_payment,
            remaining_balance=remaining_balance,
            full_obligation=full_obligation,
        )
