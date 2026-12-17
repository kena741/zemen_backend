"""Admin Bookings API router."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

BookingStatus = Literal[
    "pending",
    "accepted",
    "rejected",
    "on_the_way",
    "in_progress",
    "hold",
    "completed",
    "pending_extra_payment",
    "pending_approval",
    "admin_paid",
]

from app.api.v1.schemas.admin.requests.bookings import (
    BookingPaymentWebhookRequest,
    CreateBookingRequest,
    InitiateBookingPaymentRequest,
    RecollectBookingPaymentRequest,
    SettleBookingPaymentRequest,
    UpdateBookingClearanceRequest,
    UpdateBookingNoteRequest,
    UpdateBookingStatusRequest,
    VerifyBookingPaymentRequest,
)
from app.api.v1.schemas.admin.responses.bookings import (
    BookingDetailResponseItem,
    BookingListResponse,
    BookingPaymentInitiateResponse,
    BookingSingleResponse,
    BookingTransitionResponse,
    BookingWalletLedgerItemResponse,
    BookingWalletLedgerResponse,
    CommissionConfigResponse,
)
from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services import chapa_client
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.booking_service import BookingAdminService
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.booking_admin_repo import BookingAdminRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_repo import ServiceRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-bookings"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadBookings = Annotated[AdminContext, Depends(require_admin_permission("bookings:read"))]
CanWriteBookings = Annotated[AdminContext, Depends(require_admin_permission("bookings:write"))]


def _get_booking_service(db: AsyncSession) -> BookingAdminService:
    audit_repo = ActivityLogRepository(db)
    audit_service = AdminAuditService(audit_repo)
    bkg_repo = BookingAdminRepository(db)
    prov_repo = ProviderRepository(db)
    cust_repo = CustomerRepository(db)
    srv_repo = ServiceRepository(db)
    return BookingAdminService(
        booking_repo=bkg_repo,
        provider_repo=prov_repo,
        customer_repo=cust_repo,
        service_repo=srv_repo,
        audit_service=audit_service,
    )


@router.get(
    "/bookings",
    response_model=BookingListResponse,
    operation_id="admin_bookings_list",
    summary="List all bookings with filters",
)
async def list_bookings(
    _: CanReadBookings,
    db: Db,
    statuses: list[BookingStatus] | None = Query(default=None),
    status: BookingStatus | None = Query(default=None),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
) -> BookingListResponse:
    filter_statuses = [s for s in statuses] if statuses else ([status] if status else None)
    service = _get_booking_service(db)
    items = await service.list_bookings(
        statuses=filter_statuses,
        include_archived=include_archived,
        offset=offset,
        limit=limit,
    )
    return BookingListResponse(data=[BookingDetailResponseItem.model_validate(i) for i in items])


@router.get(
    "/bookings/badge-count",
    operation_id="admin_bookings_badge_count",
    summary="Count pending bookings for sidebar badge",
)
async def get_bookings_badge_count(_: CanReadBookings, db: Db) -> dict[str, int]:
    service = _get_booking_service(db)
    count = await service.count_badge()
    return {"count": count}


@router.get(
    "/bookings/commission-config",
    response_model=CommissionConfigResponse,
    operation_id="admin_bookings_commission_config",
    summary="Get admin commission rate configuration",
)
async def get_commission_config(_: CanReadBookings, db: Db) -> CommissionConfigResponse:
    service = _get_booking_service(db)
    config = await service.get_commission_config()
    return CommissionConfigResponse.model_validate(config)


@router.post(
    "/bookings",
    response_model=BookingSingleResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_bookings_create",
    summary="Create a new booking as admin",
)
async def create_booking(
    body: CreateBookingRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> BookingSingleResponse:
    service = _get_booking_service(db)
    created = await service.create_booking(
        provider_id=body.provider_id,
        service_id=body.service_id,
        customer_id=body.customer_id,
        booking_date=body.booking_date,
        quantity=body.quantity,
        description=body.description,
        payment_path=body.payment_path,
        booking_address=body.booking_address,
        coupon_id=body.coupon_id,
        coupon_code=body.coupon_code,
        unit_price=body.unit_price,
        ctx=ctx,
    )
    return BookingSingleResponse(data=BookingDetailResponseItem.model_validate(created))


def _build_clearance_meta(
    raw: Any, existing: dict[str, Any]
) -> tuple[dict[str, Any], float] | None:
    """Mirror lolelink-admin buildClearanceMeta for staging backend parity."""
    if not isinstance(raw, dict):
        return None
    try:
        salary = float(raw.get("providerSalary"))
    except (TypeError, ValueError):
        return None
    if salary < 0:
        return None
    plan = "full" if raw.get("paymentPlan") == "full" else "half"
    from_ereft = (
        bool(raw.get("fromEreft"))
        if isinstance(raw.get("fromEreft"), bool)
        else bool(existing.get("fromEreft"))
    )
    platform_fee = 1000.0 if salary < 20000 else 2000.0
    meta: dict[str, Any] = {
        "providerSalary": round(salary, 2),
        "paymentPlan": plan,
        "fromEreft": from_ereft,
        "customerMonthly": round(salary + platform_fee, 2),
        "platformFee": platform_fee,
        "agreementFeeFirstMonth": round(salary * (0.30 if from_ereft else 0.15), 2),
    }
    if isinstance(existing.get("reminderLog"), dict):
        meta["reminderLog"] = existing["reminderLog"]
    return meta, platform_fee


def _missing_column_name(exc: Exception) -> str | None:
    """Return the missing column name for PostgreSQL undefined_column (42703)."""
    orig = getattr(exc, "orig", exc)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate != "42703":
        return None
    message = str(exc)
    for column in (
        "clearanceMeta",
        "adminCommission",
        "hire_stage",
        "testing_started_at",
        "testing_ends_at",
        "hire_cancelled_from",
    ):
        if column in message:
            return column
    return "unknown"


async def _load_clearance_meta(db: AsyncSession, booking_id: UUID) -> dict[str, Any] | None:
    """Read clearanceMeta without touching the ORM model (older DBs may lack the column)."""
    try:
        async with db.begin_nested():
            res = await db.execute(
                text('select "clearanceMeta" from booked_service where id = :id'),
                {"id": booking_id},
            )
            value = res.scalar_one_or_none()
    except Exception as exc:
        if _missing_column_name(exc) == "clearanceMeta":
            return None
        raise
    if isinstance(value, str):
        value = json.loads(value)
    return value if isinstance(value, dict) else None


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    return None if value is None else str(value)


async def _update_booking_hire_stage(
    db: AsyncSession,
    booking_id: UUID,
    body: UpdateBookingClearanceRequest,
    ctx: CanWriteBookings,
) -> dict[str, Any]:
    """Move a booking on the hire pipeline (upcoming → testing → hired)."""
    try:
        async with db.begin_nested():
            res = await db.execute(
                text(
                    "select hire_stage, testing_started_at, testing_ends_at, "
                    "hire_cancelled_from, admin_note from booked_service where id = :id"
                ),
                {"id": booking_id},
            )
            row = res.mappings().first()
    except Exception as exc:
        column = _missing_column_name(exc)
        if column:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"booked_service.{column} column is missing: "
                    "run migration 0017_booking_hire_stage"
                ),
            ) from exc
        raise
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    patch: dict[str, Any] = {}
    stage = body.hire_stage
    if stage == "testing":
        patch["hire_stage"] = "testing"
        if not (row["testing_started_at"] and row["testing_ends_at"]):
            if body.testing_started_at is None and body.testing_ends_at is None:
                now = datetime.now(timezone.utc)
                patch["testing_started_at"] = now
                patch["testing_ends_at"] = now + timedelta(days=2)
    elif stage == "cancelled":
        patch["hire_stage"] = "cancelled"
        patch["hire_cancelled_from"] = (
            row["hire_stage"]
            if row["hire_stage"] in ("upcoming", "testing", "hired")
            else "upcoming"
        )
    elif stage is not None:
        patch["hire_stage"] = stage
    if body.testing_started_at is not None:
        patch["testing_started_at"] = body.testing_started_at
    if body.testing_ends_at is not None:
        patch["testing_ends_at"] = body.testing_ends_at
    note = (body.admin_note or "").strip()
    if note:
        prev = (row["admin_note"] or "").strip()
        patch["admin_note"] = f"{prev}\n{note}" if prev else note

    if not patch:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="No hire fields to update"
        )

    set_clause = ", ".join(f"{column} = :{column}" for column in patch)
    try:
        async with db.begin_nested():
            res = await db.execute(
                text(f"update booked_service set {set_clause} where id = :id"),
                {"id": booking_id, **patch},
            )
            if not res.rowcount:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found"
                )
    except HTTPException:
        raise
    except Exception as exc:
        column = _missing_column_name(exc)
        if column:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"booked_service.{column} column is missing: "
                    "run migration 0017_booking_hire_stage"
                ),
            ) from exc
        raise

    await AdminAuditService(ActivityLogRepository(db)).log_action(
        action="booking.hire_stage.update",
        resource_type="booking",
        resource_id=str(booking_id),
        summary="Updated booking hire pipeline",
        metadata={key: str(value) for key, value in patch.items()},
        ctx=ctx,
    )
    return {
        "data": {
            "id": str(booking_id),
            "hireStage": patch.get("hire_stage", row["hire_stage"]),
            "testingStartedAt": _iso(
                patch.get("testing_started_at", row["testing_started_at"])
            ),
            "testingEndsAt": _iso(patch.get("testing_ends_at", row["testing_ends_at"])),
            "hireCancelledFrom": patch.get(
                "hire_cancelled_from", row["hire_cancelled_from"]
            ),
            "adminNote": patch.get("admin_note", row["admin_note"]),
        }
    }


@router.get(
    "/bookings/{booking_id}",
    response_model=BookingSingleResponse,
    operation_id="admin_bookings_get_by_id",
    summary="Get booking details by ID",
)
async def get_booking(
    booking_id: UUID,
    _: CanReadBookings,
    db: Db,
) -> BookingSingleResponse:
    service = _get_booking_service(db)
    booking = await service.get_booking(booking_id)
    item = BookingDetailResponseItem.model_validate(booking)
    clearance_meta = await _load_clearance_meta(db, booking_id)
    if clearance_meta is not None:
        item = item.model_copy(update={"clearance_meta": clearance_meta})
    return BookingSingleResponse(data=item)


@router.patch(
    "/bookings/{booking_id}",
    operation_id="admin_bookings_update_clearance",
    summary="Save provider clearance (salary + payment plan) on a booking",
)
async def update_booking_clearance(
    booking_id: UUID,
    body: UpdateBookingClearanceRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    has_hire = (
        body.hire_stage is not None
        or body.testing_started_at is not None
        or body.testing_ends_at is not None
    )
    if has_hire and body.clearance_meta is None:
        return await _update_booking_hire_stage(db, booking_id, body, ctx)
    existing = await _load_clearance_meta(db, booking_id) or {}
    built = _build_clearance_meta(body.clearance_meta, existing)
    if built is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="clearanceMeta.providerSalary is required",
        )
    meta, platform_fee = built
    plan = meta["paymentPlan"]

    try:
        async with db.begin_nested():
            res = await db.execute(
                text(
                    'update booked_service set "clearanceMeta" = cast(:meta as jsonb), '
                    '"adminCommission" = :fee where id = :id'
                ),
                {"meta": json.dumps(meta), "fee": platform_fee, "id": booking_id},
            )
            if not res.rowcount:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found"
                )
    except HTTPException:
        raise
    except Exception as exc:
        column = _missing_column_name(exc)
        if column:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"booked_service.{column} column is missing in this database",
            ) from exc
        raise

    await AdminAuditService(ActivityLogRepository(db)).log_action(
        action="booking.clearance.update",
        resource_type="booking",
        resource_id=str(booking_id),
        summary="Updated booking provider clearance",
        metadata={"paymentPlan": plan, "providerSalary": meta["providerSalary"]},
        ctx=ctx,
    )
    return {
        "data": {
            "id": str(booking_id),
            "clearanceMeta": meta,
            "adminCommission": platform_fee,
        }
    }


@router.patch(
    "/bookings/{booking_id}/status",
    response_model=BookingTransitionResponse,
    operation_id="admin_bookings_update_status",
    summary="Update booking status with commission deduction and wallet payouts",
)
async def update_booking_status(
    booking_id: UUID,
    body: UpdateBookingStatusRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> BookingTransitionResponse:
    service = _get_booking_service(db)
    res = await service.update_status(
        booking_id=booking_id,
        new_status=body.status,
        apply_commission=body.apply_commission,
        commission_percent=body.commission_percent,
        notify_provider=body.notify_provider,
        notify_customer=body.notify_customer,
        ctx=ctx,
    )
    return BookingTransitionResponse(
        ok=res.ok,
        status=res.status,
        unchanged=res.unchanged,
        provider_payout=res.provider_payout,
        customer_refund=res.customer_refund,
    )


@router.patch(
    "/bookings/{booking_id}/note",
    response_model=BookingSingleResponse,
    operation_id="admin_bookings_update_note",
    summary="Update booking admin follow-up note",
)
async def update_booking_note(
    booking_id: UUID,
    body: UpdateBookingNoteRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> BookingSingleResponse:
    service = _get_booking_service(db)
    updated = await service.update_note(booking_id, body.admin_note, ctx=ctx)
    return BookingSingleResponse(data=BookingDetailResponseItem.model_validate(updated))


@router.delete(
    "/bookings/{booking_id}",
    status_code=status.HTTP_200_OK,
    operation_id="admin_bookings_delete",
    summary="Delete booking and cascade related payments/notifications",
)
async def delete_booking(
    booking_id: UUID,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, bool]:
    service = _get_booking_service(db)
    await service.delete_booking(booking_id, ctx=ctx)
    return {"ok": True}


@router.post(
    "/bookings/payment",
    response_model=BookingPaymentInitiateResponse,
    operation_id="admin_bookings_initiate_payment_body",
    summary="Initiate Chapa payment checkout for booking (payload path)",
)
async def initiate_payment_body(
    body: InitiateBookingPaymentRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> BookingPaymentInitiateResponse:
    if not body.booking_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="bookingId is required",
        )
    service = _get_booking_service(db)
    res = await service.initiate_payment(body.booking_id, phone_number=body.phone_number, ctx=ctx)
    return BookingPaymentInitiateResponse.model_validate(res)


@router.post(
    "/bookings/payment/verify",
    operation_id="admin_bookings_verify_payment_body",
    summary="Verify booking payment status (payload path)",
)
async def verify_payment_body(
    body: VerifyBookingPaymentRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    service = _get_booking_service(db)
    return await service.verify_payment(body.booking_id, ctx=ctx)


@router.post(
    "/bookings/payment/webhook",
    operation_id="admin_bookings_payment_webhook",
    summary="Chapa payment webhook handler",
)
async def handle_payment_webhook(
    request: Request,
    body: BookingPaymentWebhookRequest,
    db: Db,
) -> dict[str, Any]:
    sig = request.headers.get("x-chapa-signature") or request.headers.get("chapa-signature")
    if sig:
        raw_body = await request.body()
        if not chapa_client.verify_webhook_signature(raw_body, sig):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Chapa webhook signature")

    tx_ref = body.tx_ref or body.reference
    if not tx_ref or not tx_ref.startswith("bkg-"):
        return {"status": "ignored"}

    status_val = (body.status or "").lower()
    service = _get_booking_service(db)
    if status_val in ("success", "paid"):
        try:
            parts = tx_ref.split("-")
            if len(parts) >= 2:
                booking_hex = parts[1]
                from sqlalchemy import String, cast, func, select
                from app.persistence.sqlalchemy.models.booking import BookedService
                stmt = select(BookedService).where(func.replace(cast(BookedService.id, String), "-", "").startswith(booking_hex))
                res = await db.execute(stmt)
                b = res.scalar_one_or_none()
                if b:
                    await service.verify_payment(b.id, tx_ref=tx_ref)
                    return {"status": "success", "booking_id": str(b.id), "tx_ref": tx_ref}
        except Exception:
            pass

    return {"status": "success", "tx_ref": tx_ref}


@router.post(
    "/bookings/{booking_id}/payment",
    response_model=BookingPaymentInitiateResponse,
    operation_id="admin_bookings_initiate_payment",
    summary="Initiate Chapa payment checkout for booking",
)
async def initiate_payment(
    booking_id: UUID,
    body: InitiateBookingPaymentRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> BookingPaymentInitiateResponse:
    service = _get_booking_service(db)
    res = await service.initiate_payment(booking_id, phone_number=body.phone_number, ctx=ctx)
    return BookingPaymentInitiateResponse.model_validate(res)


@router.post(
    "/bookings/{booking_id}/payment/verify",
    operation_id="admin_bookings_verify_payment",
    summary="Verify booking payment status",
)
async def verify_payment(
    booking_id: UUID,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    service = _get_booking_service(db)
    return await service.verify_payment(booking_id, ctx=ctx)


@router.post(
    "/bookings/{booking_id}/recollect-payment",
    operation_id="admin_bookings_recollect_payment",
    summary="Re-collect booking payment via wallet or mark paid",
)
async def recollect_payment(
    booking_id: UUID,
    body: RecollectBookingPaymentRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    service = _get_booking_service(db)
    return await service.recollect_payment(booking_id, mode=body.mode, ctx=ctx)


@router.post(
    "/bookings/{booking_id}/settle-payment",
    operation_id="admin_bookings_settle_payment",
    summary="Settle hybrid booking payment (platform + cash + commission)",
)
async def settle_payment(
    booking_id: UUID,
    body: SettleBookingPaymentRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    service = _get_booking_service(db)
    return await service.settle_payment(
        booking_id,
        job_total=body.job_total,
        platform_collected=body.platform_collected,
        cash_to_provider=body.cash_to_provider,
        commission_percent=body.commission_percent,
        commission_amount=body.commission_amount,
        complete_job=body.complete_job,
        replace_existing_payout=body.replace_existing_payout,
        ctx=ctx,
    )


@router.get(
    "/bookings/{booking_id}/wallet-ledger",
    response_model=BookingWalletLedgerResponse,
    operation_id="admin_bookings_wallet_ledger",
    summary="Get wallet ledger entries associated with this booking",
)
async def get_wallet_ledger(
    booking_id: UUID,
    _: CanReadBookings,
    db: Db,
) -> BookingWalletLedgerResponse:
    service = _get_booking_service(db)
    ledger = await service.get_wallet_ledger(booking_id)
    return BookingWalletLedgerResponse(
        data=[BookingWalletLedgerItemResponse.model_validate(item) for item in ledger]
    )
