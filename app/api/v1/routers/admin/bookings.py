"""Admin Bookings API router."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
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
    BookingDocumentUpsertRequest,
    BookingPaymentWebhookRequest,
    CreateBookingRequest,
    CycleReminderSendRequest,
    InitiateBookingPaymentRequest,
    PatchBookingOpsRequest,
    RecollectBookingPaymentRequest,
    SettleBookingPaymentRequest,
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
from app.config import settings
from app.core.security.admin_deps import AdminContext, get_admin_context, require_admin_permission
from app.core.security.deps import bearer
from app.core.services import chapa_client
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.booking_ops_service import BookingOpsAdminService
from app.core.services.admin.booking_service import BookingAdminService
from app.jobs.cycle_reminders import run_cycle_reminder_cron
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.booking_admin_repo import BookingAdminRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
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


def _get_booking_ops(db: AsyncSession) -> BookingOpsAdminService:
    audit = AdminAuditService(ActivityLogRepository(db))
    return BookingOpsAdminService(
        db=db,
        audit_service=audit,
        provider_repo=ProviderRepository(db),
        customer_repo=CustomerRepository(db),
        company_repo=ProviderCompanyRepository(db),
        settings_repo=AppSettingsRepository(db),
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


@router.get(
    "/bookings/cycle-reminders",
    operation_id="admin_bookings_cycle_reminders",
    summary="List payment-due and cycle-end reminders",
)
async def list_cycle_reminders(
    _: CanReadBookings,
    db: Db,
    provider_id: UUID | None = Query(default=None, alias="providerId"),
    customer_id: UUID | None = Query(default=None, alias="customerId"),
) -> dict[str, Any]:
    ops = _get_booking_ops(db)
    rows = await ops.list_cycle_reminders(provider_id=provider_id, customer_id=customer_id)
    return {"data": rows}


@router.post(
    "/bookings/cycle-reminders/run",
    operation_id="admin_bookings_cycle_reminders_run",
    summary="Cron: auto-send due payment and cycle reminders",
)
async def run_cycle_reminders_cron(
    request: Request,
    db: Db,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    dry_run: bool = Query(default=False, alias="dryRun"),
    channel: Literal["sms", "push", "both"] = Query(default="both"),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    if not settings.CYCLE_REMINDER_CRON_ENABLED and not dry_run:
        return {"ok": True, "skipped": "CYCLE_REMINDER_CRON_ENABLED=false"}

    secret = (settings.CRON_SECRET or "").strip()
    header = (request.headers.get("x-cron-secret") or "").strip()
    ctx: AdminContext | None = None
    if secret and header and header == secret:
        ctx = None
    else:
        if not creds:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Provide X-Cron-Secret or admin Bearer token",
            )
        ctx = await get_admin_context(request, creds, db)
        if not ctx.can("notifications:write"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions"
            )

    from app.api.v1.routers.admin.push import (
        AdminPushNotifyRequest,
        _customer_service,
        _provider_service,
        _wants_push,
        _wants_sms,
        admin_push_notify,
    )
    from app.core.sms.provider import get_sms_provider
    from app.persistence.repositories.customer_repo import CustomerRepository
    from app.persistence.repositories.provider_repo import ProviderRepository

    async def notify_fn(**kwargs: Any) -> Any:
        if ctx is not None:
            req = AdminPushNotifyRequest(
                audience=kwargs["audience"],
                provider_id=kwargs.get("provider_id"),
                customer_id=kwargs.get("customer_id"),
                title=kwargs["title"],
                body=kwargs["body"],
                channel=kwargs.get("channel"),
                route=kwargs.get("route"),
                event="custom",
            )
            return await admin_push_notify(req, ctx, db)

        result: dict[str, Any] = {
            "ok": True,
            "audience": kwargs["audience"],
            "push": None,
            "sms": None,
        }
        audience = kwargs["audience"]
        title = kwargs["title"]
        text = kwargs["body"]
        ch = kwargs.get("channel")
        if audience == "provider":
            if _wants_push(ch):
                result["push"] = await _provider_service(db).send_provider_push(
                    provider_id=kwargs["provider_id"],
                    title=title,
                    body=text,
                    route=kwargs.get("route"),
                    ctx=None,
                )
            if _wants_sms(ch):
                provider = await ProviderRepository(db).get_by_id(kwargs["provider_id"])
                phone = (provider.phone_number if provider else None) or ""
                result["sms"] = (
                    {
                        "sent": await get_sms_provider().send_sms(
                            phone, f"{title}: {text}"[:400]
                        ),
                        "recipient": phone,
                    }
                    if phone
                    else {"sent": False, "error": "no phone"}
                )
            return result
        if _wants_push(ch):
            result["push"] = await _customer_service(db).send_customer_push(
                customer_id=kwargs["customer_id"],
                title=title,
                body=text,
                route=kwargs.get("route"),
                ctx=None,
            )
        if _wants_sms(ch):
            customer = await CustomerRepository(db).get_by_id(kwargs["customer_id"])
            phone = (customer.phone if customer else None) or ""
            result["sms"] = (
                {
                    "sent": await get_sms_provider().send_sms(phone, f"{title}: {text}"[:400]),
                    "recipient": phone,
                }
                if phone
                else {"sent": False, "error": "no phone"}
            )
        return result

    return await run_cycle_reminder_cron(
        db,
        notify_fn=notify_fn,
        channel=channel,
        dry_run=dry_run,
        limit=limit,
    )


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
    return BookingSingleResponse(data=BookingDetailResponseItem.model_validate(booking))


@router.patch(
    "/bookings/{booking_id}",
    operation_id="admin_bookings_patch_ops",
    summary="Patch booking clearance, commission, or parties",
)
async def patch_booking_ops(
    booking_id: UUID,
    body: PatchBookingOpsRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    ops = _get_booking_ops(db)
    dumped = body.model_dump(exclude_unset=True, by_alias=False)
    data = await ops.patch_booking(
        booking_id,
        clearance_meta=dumped["clearance_meta"] if "clearance_meta" in dumped else ...,
        admin_commission=dumped.get("admin_commission"),
        admin_note=dumped.get("admin_note"),
        provider_id=dumped.get("provider_id"),
        customer_id=dumped.get("customer_id"),
        handyman_id=dumped["handyman_id"] if "handyman_id" in dumped else ...,
        provider_myself=dumped.get("provider_myself"),
        ctx=ctx,
    )
    return {"data": data}


@router.post(
    "/bookings/{booking_id}/cycle-reminders/send",
    operation_id="admin_bookings_cycle_reminders_send",
    summary="Manually send a cycle or payment reminder",
)
async def send_cycle_reminder(
    booking_id: UUID,
    body: CycleReminderSendRequest,
    ctx: Annotated[AdminContext, Depends(require_admin_permission("notifications:write"))],
    db: Db,
) -> dict[str, Any]:
    from app.api.v1.routers.admin.push import admin_push_notify, AdminPushNotifyRequest

    ops = _get_booking_ops(db)

    async def notify_fn(**kwargs: Any) -> Any:
        req = AdminPushNotifyRequest(
            audience=kwargs["audience"],
            provider_id=kwargs.get("provider_id"),
            customer_id=kwargs.get("customer_id"),
            title=kwargs["title"],
            body=kwargs["body"],
            channel=kwargs.get("channel"),
            route=kwargs.get("route"),
            event="custom",
        )
        return await admin_push_notify(req, ctx, db)

    return await ops.send_cycle_reminder(
        booking_id,
        kind=body.kind,
        channel=body.channel,
        offset_days=body.offset_days,
        due_at=body.due_at,
        amount=body.amount,
        label=body.label,
        audience=body.audience,
        notify_fn=notify_fn,
        ctx=ctx,
    )


@router.get(
    "/bookings/{booking_id}/documents",
    operation_id="admin_bookings_list_documents",
    summary="List booking compliance documents",
)
async def list_booking_documents(
    booking_id: UUID,
    _: CanReadBookings,
    db: Db,
) -> dict[str, Any]:
    return await _get_booking_ops(db).list_documents(booking_id)


@router.post(
    "/bookings/{booking_id}/documents",
    operation_id="admin_bookings_upsert_document",
    summary="Upsert a booking compliance document",
)
async def upsert_booking_document(
    booking_id: UUID,
    body: BookingDocumentUpsertRequest,
    ctx: CanWriteBookings,
    db: Db,
) -> dict[str, Any]:
    ops = _get_booking_ops(db)
    data = await ops.upsert_document(
        booking_id,
        doc_type=body.doc_type,
        storage_url=body.storage_url,
        file_name=body.file_name,
        uploaded_by=ctx.admin_id,
        ctx=ctx,
    )
    return {"data": data}


@router.delete(
    "/bookings/{booking_id}/documents",
    operation_id="admin_bookings_delete_document",
    summary="Delete a booking compliance document",
)
async def delete_booking_document(
    booking_id: UUID,
    ctx: CanWriteBookings,
    db: Db,
    doc_id: UUID | None = Query(default=None, alias="docId"),
    doc_type: str | None = Query(default=None, alias="docType"),
) -> dict[str, Any]:
    return await _get_booking_ops(db).delete_document(
        booking_id, doc_id=doc_id, doc_type=doc_type, ctx=ctx
    )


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
        commission_amount=body.commission_amount,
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
