"""Customer-facing service for creating, viewing, and cancelling custom service offers."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from app.domain.exceptions import EntityNotFoundError
from app.domain.exceptions.offer import (
    ServiceOfferConflictError,
    ServiceOfferNotFoundError,
    ServiceOfferPermissionError,
    ServiceOfferStateError,
    ServiceOfferValidationError,
)
from app.domain.offer import ServiceOfferDomain
from app.persistence.repositories.service_offer_repo import ServiceOfferRepository
from app.persistence.repositories.service_repo import ServiceRepository


class CustomerOffersService:
    """Service managing custom service offers created by a customer."""

    def __init__(
        self,
        offer_repo: ServiceOfferRepository,
        service_repo: ServiceRepository,
    ) -> None:
        self.offer_repo = offer_repo
        self.service_repo = service_repo

    async def list_offers(
        self, customer_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[ServiceOfferDomain]:
        return await self.offer_repo.list_for_customer(
            str(customer_id), limit=limit, offset=offset
        )

    async def get_offer(self, offer_id: UUID, customer_id: UUID) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_id_enriched(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        if offer.customer_id != str(customer_id):
            raise ServiceOfferPermissionError("You do not own this offer.")
        return offer

    async def create_offer(
        self, customer_id: UUID, payload: dict[str, Any]
    ) -> ServiceOfferDomain:
        service_id_raw = payload.get("service_id")
        provider_id_raw = payload.get("provider_id")
        offered_price = float(payload.get("offered_price") or 0.0)
        service_desc = str(payload.get("service_description") or "").strip()
        booking_address = payload.get("booking_address")

        if offered_price <= 0:
            raise ServiceOfferValidationError("offered_price must be greater than 0.")
        if not service_desc:
            raise ServiceOfferValidationError(
                "service_description is required for a custom offer."
            )
        if not isinstance(booking_address, dict) or not booking_address:
            raise ServiceOfferValidationError(
                "booking_address is required for a custom offer."
            )
        if not service_id_raw or not provider_id_raw:
            raise ServiceOfferValidationError("service_id and provider_id are required.")

        try:
            s_uuid = UUID(str(service_id_raw))
            p_uuid = UUID(str(provider_id_raw))
        except ValueError as exc:
            raise ServiceOfferValidationError(
                "service_id and provider_id must be valid UUIDs."
            ) from exc

        service = await self.service_repo.get_by_id(s_uuid)
        if not service:
            raise EntityNotFoundError("Service", s_uuid)
        if (
            service.is_archived
            or not service.active
            or not service.status
            or not service.approved
        ):
            raise ServiceOfferValidationError(
                "This service is currently unavailable for custom offers."
            )
        if not service.allows_custom_offer:
            raise ServiceOfferValidationError(
                "This service does not allow custom pricing offers."
            )
        if service.provider_id != p_uuid:
            raise ServiceOfferValidationError(
                "provider_id does not match the owner of this service."
            )

        c_str = str(customer_id)
        p_str = str(p_uuid)
        s_str = str(s_uuid)
        if await self.offer_repo.has_pending_offer(s_str, c_str, p_str):
            raise ServiceOfferConflictError(
                "You already have a pending offer for this service. Please wait for provider response."
            )

        data = {
            "id": uuid4(),
            "service_id": s_str,
            "customer_id": c_str,
            "provider_id": p_str,
            "offered_price": offered_price,
            "message": payload.get("message"),
            "booking_date": payload.get("booking_date"),
            "booking_address": booking_address,
            "service_description": service_desc,
            "expires_at": payload.get("expires_at"),
            "status": "pending",
        }
        return await self.offer_repo.create_offer(data)

    async def cancel_offer(self, offer_id: UUID, customer_id: UUID) -> ServiceOfferDomain:
        offer = await self.offer_repo.get_by_id(offer_id)
        if not offer:
            raise ServiceOfferNotFoundError(offer_id)
        if offer.customer_id != str(customer_id):
            raise ServiceOfferPermissionError("You do not own this offer.")
        if offer.status != "pending":
            raise ServiceOfferStateError(
                offer.status,
                "cancelled",
                "Only pending offers can be cancelled.",
            )

        updated = await self.offer_repo.update_status(offer_id, "cancelled")
        if not updated:
            raise ServiceOfferNotFoundError(offer_id)
        return updated
