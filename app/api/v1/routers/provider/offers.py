"""Provider custom service offer management endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.routers.provider.deps import get_provider_offers_service
from app.api.v1.schemas.common import Page, PageMeta
from app.api.v1.schemas.provider.offers import BookingOut, ServiceOfferOut
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderOffersService

router = APIRouter(prefix="/providers", tags=["Provider Offers"])


@router.get(
    "/me/offers",
    response_model=Page[ServiceOfferOut],
    operation_id="providers_list_offers",
    summary="List custom service offers received by the authenticated provider",
)
async def list_my_offers(
    ctx: RequireProvider,
    service: Annotated[ProviderOffersService, Depends(get_provider_offers_service)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[ServiceOfferOut]:
    assert ctx.provider_id is not None
    rows = await service.list_offers(ctx.provider_id, limit=limit, offset=offset)
    return Page(
        items=[ServiceOfferOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.get(
    "/me/offers/{offer_id}",
    response_model=ServiceOfferOut,
    operation_id="providers_get_offer",
    summary="Get a single service offer targeted to the authenticated provider",
)
async def get_my_offer(
    offer_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderOffersService, Depends(get_provider_offers_service)],
) -> ServiceOfferOut:
    assert ctx.provider_id is not None
    item = await service.get_offer(offer_id=offer_id, provider_id=ctx.provider_id)
    return ServiceOfferOut.model_validate(item)


@router.post(
    "/me/offers/{offer_id}/accept",
    response_model=ServiceOfferOut,
    operation_id="providers_accept_offer",
    summary="Provider accepts a pending offer, creates a booking, and links booking ID",
)
async def accept_my_offer(
    offer_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderOffersService, Depends(get_provider_offers_service)],
) -> ServiceOfferOut:
    assert ctx.provider_id is not None
    await service.accept_and_book(offer_id=offer_id, provider_id=ctx.provider_id)
    updated_offer = await service.get_offer(offer_id=offer_id, provider_id=ctx.provider_id)
    return ServiceOfferOut.model_validate(updated_offer)


@router.post(
    "/me/offers/{offer_id}/create-booking",
    response_model=BookingOut,
    operation_id="providers_create_booking_from_offer",
    summary="Create booking from an accepted or pending custom offer",
)
async def create_booking_from_offer(
    offer_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderOffersService, Depends(get_provider_offers_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    booking = await service.accept_and_book(offer_id=offer_id, provider_id=ctx.provider_id)
    return BookingOut.model_validate(booking)


@router.post(
    "/me/offers/{offer_id}/reject",
    response_model=ServiceOfferOut,
    operation_id="providers_reject_offer",
    summary="Provider rejects a pending custom service offer",
)
async def reject_my_offer(
    offer_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderOffersService, Depends(get_provider_offers_service)],
) -> ServiceOfferOut:
    assert ctx.provider_id is not None
    updated = await service.reject_offer(offer_id=offer_id, provider_id=ctx.provider_id)
    return ServiceOfferOut.model_validate(updated)
