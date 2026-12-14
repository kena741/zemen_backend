"""Customer custom service offer endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.customer.deps import get_customer_offers_service
from app.api.v1.schemas.common import Page, PageMeta
from app.api.v1.schemas.customer.offers import CustomerOfferCreate, ServiceOfferOut
from app.core.security.deps import RequireCustomer
from app.core.services.customer import CustomerOffersService

router = APIRouter(prefix="/customers", tags=["Customer Offers"])


@router.get(
    "/me/offers",
    response_model=Page[ServiceOfferOut],
    operation_id="customers_list_offers",
    summary="List custom service offers created by the authenticated customer",
)
async def list_my_offers(
    ctx: RequireCustomer,
    service: Annotated[CustomerOffersService, Depends(get_customer_offers_service)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[ServiceOfferOut]:
    assert ctx.customer_id is not None
    rows = await service.list_offers(ctx.customer_id, limit=limit, offset=offset)
    return Page(
        items=[ServiceOfferOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "/me/offers",
    response_model=ServiceOfferOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="customers_create_offer",
    summary="Create a pending custom-price service offer for the authenticated customer",
)
async def create_my_offer(
    body: CustomerOfferCreate,
    ctx: RequireCustomer,
    service: Annotated[CustomerOffersService, Depends(get_customer_offers_service)],
) -> ServiceOfferOut:
    assert ctx.customer_id is not None
    created = await service.create_offer(
        customer_id=ctx.customer_id,
        payload=body.model_dump(exclude_unset=True),
    )
    return ServiceOfferOut.model_validate(created)


@router.get(
    "/me/offers/{offer_id}",
    response_model=ServiceOfferOut,
    operation_id="customers_get_offer",
    summary="Get a single service offer owned by the authenticated customer",
)
async def get_my_offer(
    offer_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerOffersService, Depends(get_customer_offers_service)],
) -> ServiceOfferOut:
    assert ctx.customer_id is not None
    item = await service.get_offer(offer_id=offer_id, customer_id=ctx.customer_id)
    return ServiceOfferOut.model_validate(item)


@router.post(
    "/me/offers/{offer_id}/cancel",
    response_model=ServiceOfferOut,
    operation_id="customers_cancel_offer",
    summary="Customer cancels a pending custom service offer",
)
async def cancel_my_offer(
    offer_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerOffersService, Depends(get_customer_offers_service)],
) -> ServiceOfferOut:
    assert ctx.customer_id is not None
    updated = await service.cancel_offer(offer_id=offer_id, customer_id=ctx.customer_id)
    return ServiceOfferOut.model_validate(updated)
