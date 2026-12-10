"""Customer saved service details draft endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.v1.routers.customer.deps import get_customer_saved_services_service
from app.api.v1.schemas.customer.saved_services import (
    SavedServiceDetailOut,
    SavedServicesOut,
    SavedServicesWrite,
)
from app.core.security.deps import RequireCustomer
from app.core.services.customer import CustomerSavedServicesService

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get(
    "/me/service-details",
    response_model=SavedServicesOut,
    operation_id="customers_list_service_details",
    summary="List saved service details drafts for the customer",
)
async def customers_list_service_details(
    ctx: RequireCustomer,
    service: Annotated[CustomerSavedServicesService, Depends(get_customer_saved_services_service)],
) -> SavedServicesOut:
    assert ctx.customer_id is not None
    items = await service.list_for_customer(ctx.customer_id)
    return SavedServicesOut(
        customer_id=ctx.customer_id,
        service_details_list=[SavedServiceDetailOut.model_validate(i) for i in items],
    )


@router.put(
    "/me/service-details",
    response_model=SavedServicesOut,
    operation_id="customers_replace_service_details",
    summary="Replace saved service details drafts for the customer",
)
async def customers_replace_service_details(
    body: SavedServicesWrite,
    ctx: RequireCustomer,
    service: Annotated[CustomerSavedServicesService, Depends(get_customer_saved_services_service)],
) -> SavedServicesOut:
    assert ctx.customer_id is not None
    items = await service.replace_for_customer(
        ctx.customer_id,
        [i.model_dump(exclude_unset=True) for i in body.service_details_list],
    )
    return SavedServicesOut(
        customer_id=ctx.customer_id,
        service_details_list=[SavedServiceDetailOut.model_validate(i) for i in items],
    )


@router.delete(
    "/me/service-details/{detail_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="customers_delete_service_detail",
    summary="Delete a single saved service detail draft",
)
async def customers_delete_service_detail(
    detail_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerSavedServicesService, Depends(get_customer_saved_services_service)],
) -> None:
    assert ctx.customer_id is not None
    await service.delete_detail(ctx.customer_id, detail_id)
