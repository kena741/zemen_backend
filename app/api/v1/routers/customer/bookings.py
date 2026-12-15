"""Customer booking reads, creation, cancellation, deletion, and wallet payment endpoints."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.customer.deps import get_customer_bookings_service
from app.api.v1.schemas.common import Page, PageMeta
from app.api.v1.schemas.customer.bookings import (
    BookingOut,
    CancelBookingBody,
    CustomerBookingCreate,
    PayBookingWalletBody,
)
from app.core.security.deps import RequireCustomer
from app.core.services.customer import CustomerBookingsService

router = APIRouter(prefix="/customers", tags=["Customer Bookings"])


@router.get(
    "/me/bookings",
    response_model=Page[BookingOut],
    operation_id="customers_list_bookings",
    summary="List bookings for the authenticated customer",
)
async def list_my_bookings(
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
    status: str | None = Query(None),
    is_upcoming: bool = Query(False, alias="isUpcoming"),
    is_completed: bool = Query(False, alias="isCompleted"),
    include_archived: bool = Query(False, alias="includeArchived"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[BookingOut]:
    assert ctx.customer_id is not None
    rows = await service.list_bookings(
        customer_id=ctx.customer_id,
        status=status,
        is_upcoming=is_upcoming,
        is_completed=is_completed,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return Page(
        items=[BookingOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "/me/bookings",
    response_model=BookingOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="customers_create_booking",
    summary="Create a booking for the authenticated customer",
)
async def create_my_booking(
    body: CustomerBookingCreate,
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
) -> BookingOut:
    assert ctx.customer_id is not None
    created = await service.create_booking(
        customer_id=ctx.customer_id,
        payload=body.model_dump(exclude_unset=True),
    )
    return BookingOut.model_validate(created)


@router.get(
    "/me/bookings/{booking_id}",
    response_model=BookingOut,
    operation_id="customers_get_booking",
    summary="Get single booking owned by the authenticated customer",
)
async def get_my_booking(
    booking_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
) -> BookingOut:
    assert ctx.customer_id is not None
    item = await service.get_booking(customer_id=ctx.customer_id, booking_id=booking_id)
    return BookingOut.model_validate(item)


@router.post(
    "/me/bookings/{booking_id}/cancel",
    response_model=BookingOut,
    operation_id="customers_cancel_booking",
    summary="Customer cancels a pending or accepted booking",
)
async def cancel_my_booking(
    booking_id: UUID,
    body: CancelBookingBody,
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
) -> BookingOut:
    assert ctx.customer_id is not None
    updated = await service.cancel_booking(
        customer_id=ctx.customer_id,
        booking_id=booking_id,
        reason=body.reason,
    )
    return BookingOut.model_validate(updated)


@router.post(
    "/me/bookings/{booking_id}/complete",
    response_model=BookingOut,
    operation_id="customers_complete_booking",
    summary="Customer marks an active booking as completed",
)
async def complete_my_booking(
    booking_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
) -> BookingOut:
    assert ctx.customer_id is not None
    updated = await service.complete_booking(
        customer_id=ctx.customer_id,
        booking_id=booking_id,
    )
    return BookingOut.model_validate(updated)


@router.delete(
    "/me/bookings/{booking_id}/unpaid",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="customers_delete_unpaid_booking",
    summary="Delete unpaid pending booking on payment cancellation",
)
async def delete_my_unpaid_booking(
    booking_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
) -> None:
    assert ctx.customer_id is not None
    await service.delete_unpaid_pending(customer_id=ctx.customer_id, booking_id=booking_id)


@router.post(
    "/me/bookings/{booking_id}/pay-wallet",
    operation_id="customers_pay_booking_wallet",
    summary="Pay booking from customer wallet (debit + mark paid)",
)
async def pay_my_booking_wallet(
    booking_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerBookingsService, Depends(get_customer_bookings_service)],
    body: PayBookingWalletBody | None = None,
) -> dict[str, Any]:
    payload = body or PayBookingWalletBody()
    full = (
        Decimal(str(payload.full_obligation))
        if payload.full_obligation is not None
        else None
    )
    return await service.pay_with_wallet(
        ctx=ctx,
        booking_id=booking_id,
        extra_payment=payload.extra_payment,
        remaining_balance=payload.remaining_balance,
        full_obligation=full,
    )
