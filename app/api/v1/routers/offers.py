"""Shared authenticated router for Custom Service Offer lookup and booking linkage."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.offer import AttachOfferBookingBody, ServiceOfferOut
from app.core.security.deps import RequireAuth
from app.core.services.service_offer_service import ServiceOfferService
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.service_offer_repo import ServiceOfferRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/offers", tags=["Offers"])


def get_service_offer_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ServiceOfferService:
    return ServiceOfferService(
        offer_repo=ServiceOfferRepository(db),
        booking_repo=MobileBookingRepository(db),
    )


@router.get(
    "/by-booking/{booking_id}",
    response_model=ServiceOfferOut,
    operation_id="offers_get_by_booking",
    summary="Get service offer linked to a booking ID if accessible to the caller",
)
async def get_by_booking_id(
    booking_id: str,
    ctx: RequireAuth,
    service: Annotated[ServiceOfferService, Depends(get_service_offer_service)],
) -> ServiceOfferOut:
    item = await service.get_by_booking_for_actor(
        booking_id,
        roles=list(ctx.roles),
        customer_id=ctx.customer_id,
        provider_id=ctx.provider_id,
    )
    return ServiceOfferOut.model_validate(item)


@router.get(
    "/{offer_id}",
    response_model=ServiceOfferOut,
    operation_id="offers_get_by_id",
    summary="Get single service offer detail if accessible to the caller",
)
async def get_offer(
    offer_id: UUID,
    ctx: RequireAuth,
    service: Annotated[ServiceOfferService, Depends(get_service_offer_service)],
) -> ServiceOfferOut:
    item = await service.get_offer_for_actor(
        offer_id=offer_id,
        roles=list(ctx.roles),
        customer_id=ctx.customer_id,
        provider_id=ctx.provider_id,
    )
    return ServiceOfferOut.model_validate(item)


@router.post(
    "/{offer_id}/attach-booking",
    response_model=ServiceOfferOut,
    operation_id="offers_attach_booking",
    summary="Link an accepted offer to a matching booking",
)
async def attach_booking(
    offer_id: UUID,
    body: AttachOfferBookingBody,
    ctx: RequireAuth,
    service: Annotated[ServiceOfferService, Depends(get_service_offer_service)],
) -> ServiceOfferOut:
    updated = await service.attach_booking(
        offer_id=offer_id,
        booking_id=body.booking_id,
        roles=list(ctx.roles),
        customer_id=ctx.customer_id,
        provider_id=ctx.provider_id,
    )
    return ServiceOfferOut.model_validate(updated)
