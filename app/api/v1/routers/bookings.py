"""Mobile Booking router supporting setOrder upserts, lifecycle management, and earnings."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.base import MobileApiSchema
from app.api.v1.schemas.booking import (
    BookingCreate,
    BookingOut,
)
from app.api.v1.schemas.booking_actions import (
    CancelBookingBody,
)
from app.api.v1.schemas.common import Page, PageMeta
from app.core.security.deps import RequireAuth, RequireCustomer
from app.core.services import payment_writes
from app.core.services.booking_lifecycle_service import BookingLifecycleService
from app.core.services.mobile_booking_service import MobileBookingService
from app.core.services.recurring_booking_service import RecurringBookingService
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.handyman_repo import HandymanRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.deps import get_db


class PayBookingWalletBody(MobileApiSchema):
    extra_payment: bool = Field(default=False, alias="extraPayment")
    remaining_balance: bool = Field(default=False, alias="remainingBalance")
    full_obligation: float | None = Field(default=None, alias="fullObligation")


class CreateFromPaymentBody(MobileApiSchema):
    tx_ref: str = Field(alias="txRef")
    amount: float | Decimal = 0
    gateway: str = "telebirr"
    booking: BookingCreate


router = APIRouter(prefix="/bookings", tags=["Bookings"])


def get_mobile_booking_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MobileBookingService:
    return MobileBookingService(
        booking_repo=MobileBookingRepository(db),
        customer_repo=CustomerRepository(db),
        provider_repo=ProviderRepository(db),
    )


def get_booking_lifecycle_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BookingLifecycleService:
    return BookingLifecycleService(
        booking_repo=MobileBookingRepository(db),
        handyman_repo=HandymanRepository(db),
    )


def get_recurring_booking_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RecurringBookingService:
    return RecurringBookingService(session=db)


# ======================== Booking Creation & Queries ========================


@router.get(
    "",
    response_model=Page[BookingOut],
    summary="List bookings for the authenticated customer",
)
async def list_customer_bookings(
    ctx: RequireCustomer,
    service: Annotated[MobileBookingService, Depends(get_mobile_booking_service)],
    status: str | None = Query(None),
    include_archived: bool = Query(False, alias="includeArchived"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[BookingOut]:
    assert ctx.customer_id is not None
    rows = await service.list_customer_bookings(
        customer_id=ctx.customer_id,
        status=status,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return Page(
        items=[BookingOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "",
    response_model=BookingOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create or update booking (`setOrder` endpoint supporting dual casing)",
)
async def create_or_update_booking(
    body: BookingCreate,
    ctx: RequireAuth,
    service: Annotated[MobileBookingService, Depends(get_mobile_booking_service)],
) -> BookingOut:
    primary_role = "customer" if "customer" in ctx.roles else "provider"
    created = await service.create_or_update_booking(
        actor_user_id=ctx.user_id,
        actor_role=primary_role,
        payload=body.model_dump(exclude_unset=True),
        actor_customer_id=ctx.customer_id,
        actor_provider_id=ctx.provider_id,
    )
    return BookingOut.model_validate(created)


@router.post(
    "/create-with-wallet",
    summary="Atomic Initial Payment: create Booking + wallet debit (no unpaid Booking)",
)
async def create_booking_with_wallet(
    body: BookingCreate,
    ctx: RequireCustomer,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[MobileBookingService, Depends(get_mobile_booking_service)],
) -> dict[str, Any]:
    assert ctx.customer_id is not None

    async def _create(payload: dict[str, Any]):
        return await service.create_or_update_booking(
            actor_user_id=ctx.user_id,
            actor_role="customer",
            payload=payload,
            actor_customer_id=ctx.customer_id,
            actor_provider_id=None,
        )

    return await payment_writes.create_booking_with_wallet(
        db,
        ctx=ctx,
        create_booking=_create,
        payload=body.model_dump(exclude_unset=True),
    )


@router.post(
    "/create-from-payment",
    summary="Idempotent Initial Payment: create paid Booking after gateway settlement",
)
async def create_booking_from_payment(
    body: CreateFromPaymentBody,
    ctx: RequireCustomer,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[MobileBookingService, Depends(get_mobile_booking_service)],
) -> dict[str, Any]:
    assert ctx.customer_id is not None

    async def _create(payload: dict[str, Any]):
        return await service.create_or_update_booking(
            actor_user_id=ctx.user_id,
            actor_role="customer",
            payload=payload,
            actor_customer_id=ctx.customer_id,
            actor_provider_id=None,
        )

    amount = Decimal(str(body.amount or 0))
    return await payment_writes.create_booking_from_gateway_payment(
        db,
        ctx=ctx,
        tx_ref=body.tx_ref,
        amount=amount,
        gateway=(body.gateway or "telebirr").strip().lower(),
        create_booking=_create,
        payload=body.booking.model_dump(exclude_unset=True),
    )


@router.get(
    "/{booking_id}",
    response_model=BookingOut,
    summary="Get single booking detail if owned by customer or provider",
)
async def get_booking_by_id(
    booking_id: UUID,
    ctx: RequireAuth,
    service: Annotated[MobileBookingService, Depends(get_mobile_booking_service)],
) -> BookingOut:
    primary_role = "admin" if "admin" in ctx.roles else ("customer" if "customer" in ctx.roles else "provider")
    item = await service.get_booking(
        booking_id=booking_id,
        actor_user_id=ctx.user_id,
        actor_role=primary_role,
        customer_id=ctx.customer_id,
        provider_id=ctx.provider_id,
    )
    return BookingOut.model_validate(item)


@router.delete(
    "/{booking_id}/unpaid",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete unpaid pending booking on payment cancellation",
)
async def delete_unpaid_pending_booking(
    booking_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[MobileBookingService, Depends(get_mobile_booking_service)],
) -> None:
    assert ctx.customer_id is not None
    await service.delete_unpaid_pending(booking_id=booking_id, customer_id=ctx.customer_id)


# ======================== Customer Lifecycle Transitions ========================


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingOut,
    summary="Customer cancels booking",
)
async def cancel_booking(
    booking_id: UUID,
    body: CancelBookingBody,
    ctx: RequireCustomer,
    lifecycle: Annotated[BookingLifecycleService, Depends(get_booking_lifecycle_service)],
) -> BookingOut:
    assert ctx.customer_id is not None
    updated = await lifecycle.transition_status(
        booking_id=booking_id,
        actor_role="customer",
        actor_id=ctx.customer_id,
        new_status="cancelled",
        reason=body.reason,
    )
    return BookingOut.model_validate(updated)


@router.post(
    "/{booking_id}/pay-wallet",
    summary="Pay booking from customer wallet (debit + mark paid)",
)
async def pay_booking_wallet(
    booking_id: UUID,
    ctx: RequireCustomer,
    db: Annotated[AsyncSession, Depends(get_db)],
    body: PayBookingWalletBody | None = None,
) -> dict[str, Any]:
    payload = body or PayBookingWalletBody()
    full = (
        Decimal(str(payload.full_obligation))
        if payload.full_obligation is not None
        else None
    )
    return await payment_writes.pay_booking_with_wallet(
        db,
        ctx=ctx,
        booking_id=booking_id,
        extra_payment=payload.extra_payment,
        remaining_balance=payload.remaining_balance,
        full_obligation=full,
    )


@router.post(
    "/recurring-cycle-due/scan",
    summary="Background scan: identify and notify bookings due for their next recurring cycle",
)
async def scan_recurring_cycles(
    recurring: Annotated[RecurringBookingService, Depends(get_recurring_booking_service)],
) -> dict[str, Any]:
    count = await recurring.scan_and_notify_due_cycles()
    return {"status": "ok", "flagged_count": count}
