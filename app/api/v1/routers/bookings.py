"""Shared Mobile Booking router supporting setOrder upserts, detail lookup, and recurring scans."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.booking import (
    BookingCreate,
    BookingOut,
)
from app.core.security.deps import RequireAuth
from app.core.services.mobile_booking_service import MobileBookingService
from app.core.services.recurring_booking_service import RecurringBookingService
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/bookings", tags=["Bookings"], include_in_schema=False)


def get_mobile_booking_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MobileBookingService:
    return MobileBookingService(
        booking_repo=MobileBookingRepository(db),
        customer_repo=CustomerRepository(db),
        provider_repo=ProviderRepository(db),
    )


def get_recurring_booking_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RecurringBookingService:
    return RecurringBookingService(session=db)


# ======================== Shared Booking Endpoints ========================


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


@router.post(
    "/recurring-cycle-due/scan",
    summary="Background scan: identify and notify bookings due for their next recurring cycle",
)
async def scan_recurring_cycles(
    recurring: Annotated[RecurringBookingService, Depends(get_recurring_booking_service)],
) -> dict[str, Any]:
    count = await recurring.scan_and_notify_due_cycles()
    return {"status": "ok", "flagged_count": count}
