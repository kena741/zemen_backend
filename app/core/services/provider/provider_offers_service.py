"""Provider-facing service for viewing, accepting, booking, and rejecting custom offers."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.core.services.booking_notifications import notify_booking_event
from app.core.services.notification_service import NotificationService
from app.domain.booking import BookingDomain
from app.domain.exceptions.offer import (
    ServiceOfferNotFoundError,
    ServiceOfferPermissionError,
    ServiceOfferStateError,
)
from app.domain.offer import ServiceOfferDomain
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.notification_repo import NotificationRepository
from app.persistence.repositories.service_offer_repo import ServiceOfferRepository


class ProviderOffersService:
    """Service managing custom service offers received by a provider."""

    def __init__(
        self,
        offer_repo: ServiceOfferRepository,
        booking_repo: MobileBookingRepository,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.offer_repo = offer_repo
        self.booking_repo = booking_repo
        self.notification_service = notification_service or NotificationService(
            NotificationRepository(booking_repo.session)
        )

    async def list_offers(
        self, provider_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[ServiceOfferDomain]:
        return await self.offer_repo.list_for_provider(
            str(provider_id), limit=limit, offset=offset
        )

    async def get_offer(self, offer_id: UUID, provider_id: UUID) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_id_enriched(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        if offer.provider_id != str(provider_id):
            raise ServiceOfferPermissionError("You do not own this offer.")
        return offer

    async def reject_offer(self, offer_id: UUID, provider_id: UUID) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_id(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        if offer.provider_id != str(provider_id):
            raise ServiceOfferPermissionError("You do not own this offer.")
        if offer.status != "pending":
            raise ServiceOfferStateError(
                offer.status,
                "rejected",
                "Only pending offers can be rejected.",
            )

        updated = await self.offer_repo.update_status(offer_id, "rejected")
        if not updated:
            raise ServiceOfferNotFoundError(offer_id)
        return updated

    async def accept_and_book(
        self, offer_id: UUID, provider_id: UUID
    ) -> BookingDomain:
        offer = await self.offer_repo.get_by_id_for_update(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        if offer.provider_id != str(provider_id):
            raise ServiceOfferPermissionError("You do not own this offer.")

        if offer.booking_id:
            booking = await self.booking_repo.get_by_id(UUID(offer.booking_id))
            if booking:
                return booking

        if offer.status not in {"pending", "accepted"}:
            raise ServiceOfferStateError(
                offer.status,
                "accepted",
                "Offer cannot be accepted in its current state.",
            )

        now = datetime.now(timezone.utc)
        if offer.expires_at is not None:
            expires_at = (
                offer.expires_at.replace(tzinfo=timezone.utc)
                if offer.expires_at.tzinfo is None
                else offer.expires_at.astimezone(timezone.utc)
            )
            if expires_at <= now:
                raise ServiceOfferStateError(
                    offer.status,
                    "accepted",
                    "Offer has expired.",
                )

        booking_data = {
            "id": uuid4(),
            "provider_id": UUID(offer.provider_id),
            "customer_id": UUID(offer.customer_id),
            "service_id": UUID(offer.service_id) if offer.service_id else None,
            "service_name": offer.service_description or "Custom Service Offer",
            "price": offer.offered_price,
            "total_amount": offer.offered_price,
            "sub_total": offer.offered_price,
            "booking_date": offer.booking_date or now,
            "booking_address": offer.booking_address,
            "status": "accepted",
            "payment_status": "pending_payment",
            "payment_completed": False,
        }
        new_booking = await self.booking_repo.upsert_booking(booking_data, commit=False)

        await self.offer_repo.update_status(offer_id, "accepted")
        await self.offer_repo.attach_booking(offer_id, str(new_booking.id))

        if new_booking.customer_id:
            service_label = new_booking.service_name or "your custom offer"
            await notify_booking_event(
                self.notification_service,
                booking_id=new_booking.id,
                customer_id=new_booking.customer_id,
                user_id=new_booking.customer_user_id,
                sender_id=new_booking.provider_user_id,
                recipient_role="customer",
                notif_type="booking_accepted",
                title="Offer Accepted & Booked",
                body=f"Your custom offer for {service_label} was accepted.",
            )

        return new_booking
