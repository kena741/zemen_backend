"""Customer profile and lookup endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.routers.customer.deps import get_customer_profile_service
from app.api.v1.schemas.customer.profile import (
    CustomerOut,
    CustomerPatch,
)
from app.core.security.deps import RequireCustomer
from app.core.services.customer import CustomerProfileService

router = APIRouter(prefix="/customers", tags=["Customer Profile"])


@router.get(
    "/me",
    response_model=CustomerOut,
    operation_id="customers_get_me",
    summary="Get authenticated customer profile",
)
async def get_my_profile(
    ctx: RequireCustomer,
    service: Annotated[CustomerProfileService, Depends(get_customer_profile_service)],
) -> CustomerOut:
    assert ctx.customer_id is not None
    customer = await service.get_profile(ctx.customer_id)
    return CustomerOut.model_validate(customer)


@router.patch(
    "/me",
    response_model=CustomerOut,
    operation_id="customers_update_me",
    summary="Update authenticated customer profile",
)
async def update_my_profile(
    body: CustomerPatch,
    ctx: RequireCustomer,
    service: Annotated[CustomerProfileService, Depends(get_customer_profile_service)],
) -> CustomerOut:
    assert ctx.customer_id is not None
    updated = await service.update_profile(
        customer_id=ctx.customer_id,
        patch=body.model_dump(exclude_unset=True),
    )
    return CustomerOut.model_validate(updated)


@router.delete(
    "/me",
    response_model=CustomerOut,
    operation_id="customers_archive_me",
    summary="Archive authenticated customer profile",
)
async def archive_my_profile(
    ctx: RequireCustomer,
    service: Annotated[CustomerProfileService, Depends(get_customer_profile_service)],
) -> CustomerOut:
    assert ctx.customer_id is not None
    archived = await service.archive_profile(ctx.customer_id)
    return CustomerOut.model_validate(archived)


@router.get(
    "",
    response_model=CustomerOut,
    operation_id="customers_lookup",
    summary="Lookup customer profile by ID, phone number, or email",
)
async def lookup_customer(
    service: Annotated[CustomerProfileService, Depends(get_customer_profile_service)],
    customer_id: UUID | None = Query(default=None, alias="customerId"),
    phone: str | None = Query(default=None, min_length=4),
    email: str | None = Query(default=None, min_length=3),
) -> CustomerOut:
    customer = await service.lookup_profile(
        customer_id=customer_id,
        phone=phone,
        email=email,
    )
    return CustomerOut.model_validate(customer)
