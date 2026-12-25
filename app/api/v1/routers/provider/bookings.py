"""Provider booking management, earnings, and lifecycle endpoints."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.routers.provider.deps import get_provider_bookings_service
from app.api.v1.schemas.common import Page, PageMeta
from app.api.v1.schemas.provider.bookings import (
    AssignHandymanBody,
    BookingOut,
    MonthlyEarningsOut,
    RejectBookingBody,
    ServiceProofBody,
    SetBookingStatusBody,
    VerifyBookingOtpBody,
)
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderBookingsService

router = APIRouter(prefix="/providers", tags=["Provider Bookings"])


@router.get(
    "/me/bookings",
    response_model=Page[BookingOut],
    operation_id="providers_list_bookings",
    summary="List bookings for the authenticated provider",
)
async def list_my_bookings(
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
    status: str | None = Query(None),
    is_upcoming: bool = Query(False, alias="isUpcoming"),
    is_completed: bool = Query(False, alias="isCompleted"),
    include_archived: bool = Query(False, alias="includeArchived"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[BookingOut]:
    assert ctx.provider_id is not None
    rows = await service.list_bookings(
        provider_id=ctx.provider_id,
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


@router.get(
    "/me/bookings/earnings/monthly",
    response_model=list[MonthlyEarningsOut],
    operation_id="providers_get_monthly_earnings",
    summary="Get monthly earnings aggregate for the authenticated provider",
)
async def get_my_monthly_earnings(
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
    year: int | None = Query(None),
    include_archived: bool = Query(False, alias="includeArchived"),
    is_archived: bool | None = Query(None, include_in_schema=False),
) -> list[MonthlyEarningsOut]:
    assert ctx.provider_id is not None
    effective_include_archived = is_archived if is_archived is not None else include_archived
    earnings = await service.get_monthly_earnings(
        provider_id=ctx.provider_id,
        year=year,
        include_archived=effective_include_archived,
    )
    return [MonthlyEarningsOut.model_validate(e) for e in earnings]


@router.get(
    "/me/bookings/{booking_id}",
    response_model=BookingOut,
    operation_id="providers_get_booking",
    summary="Get single booking owned by the authenticated provider",
)
async def get_my_booking(
    booking_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    item = await service.get_booking(provider_id=ctx.provider_id, booking_id=booking_id)
    return BookingOut.model_validate(item)


@router.post(
    "/me/bookings/{booking_id}/accept",
    response_model=BookingOut,
    operation_id="providers_accept_booking",
    summary="Provider accepts a pending booking",
)
async def accept_my_booking(
    booking_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    updated = await service.accept_booking(provider_id=ctx.provider_id, booking_id=booking_id)
    return BookingOut.model_validate(updated)


@router.post(
    "/me/bookings/{booking_id}/decline",
    response_model=BookingOut,
    operation_id="providers_decline_booking",
    summary="Provider declines a pending booking",
)
async def decline_my_booking(
    booking_id: UUID,
    body: RejectBookingBody,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    updated = await service.decline_booking(
        provider_id=ctx.provider_id,
        booking_id=booking_id,
        reason=body.reason,
    )
    return BookingOut.model_validate(updated)


@router.post(
    "/me/bookings/{booking_id}/assign-handyman",
    response_model=BookingOut,
    operation_id="providers_assign_handyman",
    summary="Assign provider handyman to booking",
)
async def assign_handyman_to_booking(
    booking_id: UUID,
    body: AssignHandymanBody,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    updated = await service.assign_handyman(
        provider_id=ctx.provider_id,
        booking_id=booking_id,
        handyman_id=body.handyman_id,
    )
    return BookingOut.model_validate(updated)


@router.post(
    "/me/bookings/{booking_id}/status",
    response_model=BookingOut,
    operation_id="providers_update_booking_status",
    summary="Provider updates booking lifecycle status (in_progress, hold, pending_approval, pending_extra_payment, completed)",
)
async def update_my_booking_status(
    booking_id: UUID,
    body: SetBookingStatusBody,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    updated = await service.transition_status(
        provider_id=ctx.provider_id,
        booking_id=booking_id,
        new_status=body.status,
        reason=body.reason,
        otp=body.otp,
    )
    return BookingOut.model_validate(updated)


@router.post(
    "/me/bookings/{booking_id}/service-proof",
    response_model=BookingOut,
    operation_id="providers_update_service_proof",
    summary="Provider updates before/after service proof photos",
)
async def update_my_service_proof(
    booking_id: UUID,
    body: ServiceProofBody,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> BookingOut:
    assert ctx.provider_id is not None
    updated = await service.update_service_proof(
        provider_id=ctx.provider_id,
        booking_id=booking_id,
        proof_data=body.service_proof,
    )
    return BookingOut.model_validate(updated)


@router.post(
    "/me/bookings/{booking_id}/refund-on-decline",
    operation_id="providers_refund_on_decline",
    summary="Process customer wallet refund when provider declines paid booking",
)
async def refund_my_booking_on_decline(
    booking_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> dict[str, Any]:
    assert ctx.provider_id is not None
    return await service.refund_on_decline(provider_id=ctx.provider_id, booking_id=booking_id)


@router.post(
    "/me/bookings/{booking_id}/verify-otp",
    operation_id="providers_verify_booking_otp",
    summary="Verify booking OTP for completion",
)
async def verify_booking_otp(
    booking_id: UUID,
    body: VerifyBookingOtpBody,
    service: Annotated[ProviderBookingsService, Depends(get_provider_bookings_service)],
) -> dict[str, Any]:
    valid = await service.verify_otp(booking_id=booking_id, otp=body.otp)
    return {"valid": valid}
