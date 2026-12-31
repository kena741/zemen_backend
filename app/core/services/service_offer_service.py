"""Shared service for authenticated offer lookups and booking linkage."""

from __future__ import annotations

from uuid import UUID

from app.domain.exceptions import EntityNotFoundError
from app.domain.exceptions.offer import (
    ServiceOfferConflictError,
    ServiceOfferNotFoundError,
    ServiceOfferPermissionError,
    ServiceOfferValidationError,
)
from app.domain.offer import ServiceOfferDomain
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.service_offer_repo import ServiceOfferRepository


class ServiceOfferService:
    """Shared actor-aware service for cross-role offer lookup and booking linkage."""

    def __init__(
        self,
        offer_repo: ServiceOfferRepository,
        booking_repo: MobileBookingRepository,
    ) -> None:
        self.offer_repo = offer_repo
        self.booking_repo = booking_repo

    @staticmethod
    def _ensure_actor_access(
        offer: ServiceOfferDomain,
        *,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
    ) -> None:
        if "admin" in roles:
            return
        if customer_id is not None and offer.customer_id == str(customer_id):
            return
        if provider_id is not None and offer.provider_id == str(provider_id):
            return
        raise ServiceOfferPermissionError("You do not have access to this offer.")

    async def get_offer_for_actor(
        self,
        offer_id: UUID,
        *,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
    ) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_id_enriched(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        self._ensure_actor_access(
            offer, roles=roles, customer_id=customer_id, provider_id=provider_id
        )
        return offer

    async def get_by_booking_for_actor(
        self,
        booking_id: str,
        *,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
    ) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_booking_id(booking_id)
        if not offer:
            raise ServiceOfferNotFoundError(
                booking_id, entity_name="ServiceOffer for booking"
            )
        self._ensure_actor_access(
            offer, roles=roles, customer_id=customer_id, provider_id=provider_id
        )
        return offer

    async def attach_booking(
        self,
        offer_id: UUID,
        booking_id: str,
        *,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
    ) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_id(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        self._ensure_actor_access(
            offer, roles=roles, customer_id=customer_id, provider_id=provider_id
        )

        if (offer.status or "").lower() != "accepted":
            raise ServiceOfferConflictError(
                "Offer must be accepted before attaching a booking."
            )

        try:
            booking_uuid = UUID(str(booking_id).strip())
        except ValueError as exc:
            raise ServiceOfferValidationError("Invalid bookingId.") from exc

        if offer.booking_id and offer.booking_id != str(booking_uuid):
            raise ServiceOfferConflictError(
                "Offer already has a different booking attached."
            )

        booking = await self.booking_repo.get_by_id(booking_uuid)
        if not booking:
            raise EntityNotFoundError("Booking", booking_uuid)
        if (
            str(booking.customer_id) != offer.customer_id
            or str(booking.provider_id) != offer.provider_id
        ):
            raise ServiceOfferConflictError(
                "Booking does not match the customer and provider on this offer."
            )

        updated = await self.offer_repo.attach_booking(offer_id, str(booking_uuid))
        if not updated:
            raise ServiceOfferNotFoundError(offer_id)
        return updated
