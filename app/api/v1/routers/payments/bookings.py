"""Booking payment gateway checkout, verification, completion payout, and refund endpoints."""

from __future__ import annotations

import secrets
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.routers.payments.deps import (
    get_chapa_payment_service,
    get_telebirr_payment_service,
)
from app.api.v1.schemas.payments import (
    ChapaInitializeRequest,
    ChapaInitializeResponse,
    ChapaVerifyBody,
    PaymentWriteResult,
    TelebirrInitializeRequest,
    TelebirrInitializeResponse,
    TelebirrVerifyRequest,
)
from app.config import settings
from app.core.security.deps import RequireAuth, RequireProvider
from app.core.services import chapa_client
from app.core.services.chapa_payment_service import ChapaPaymentService
from app.core.services.payment_service import PaymentService, infer_booking_phase
from app.core.services.telebirr_payment_service import TelebirrPaymentService
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(tags=["Booking Payments"])


@router.post(
    "/chapa/initialize",
    response_model=ChapaInitializeResponse,
    summary="Initialize hosted checkout session with Chapa API",
)
async def initialize_chapa_payment(
    body: ChapaInitializeRequest,
    ctx: RequireAuth,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> ChapaInitializeResponse:
    amount = body.amount
    tx_ref = body.tx_ref
    callback_url = body.callback_url
    purpose_clean = (body.purpose or ("booking" if body.booking_id else "")).strip().lower()

    booking_record = None
    booking_due_amount = Decimal("0.00")
    booking_customer_id = ctx.customer_id
    if purpose_clean == "booking" or body.booking_id is not None:
        if body.booking_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="bookingId is required for booking payment",
            )
        payment_service = PaymentService(db)
        booking_record = await payment_service.booking_payments.get_owned_booking(body.booking_id, ctx)
        is_top_up = body.remaining_balance or body.extra_payment
        if booking_record.payment_completed is True and not is_top_up:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking already paid")

        booking_due_amount, _ = await payment_service.resolve_booking_due(
            booking_record,
            remaining_balance=body.remaining_balance,
            extra_payment=body.extra_payment,
        )
        if booking_due_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No payment due for booking",
            )
        amount = float(booking_due_amount)
        phase = "ext" if body.extra_payment else ("rem" if body.remaining_balance else "init")
        if not tx_ref:
            tx_ref = f"bkg-{body.booking_id.hex[:8]}-{phase}-{secrets.token_hex(4)}"

        booking_customer_id = booking_record.customer_id or ctx.customer_id
        if booking_customer_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Customer not resolved for booking payment",
            )
        if not callback_url:
            if settings.CHAPA_CALLBACK_URL:
                callback_url = settings.CHAPA_CALLBACK_URL
            elif (settings.API_PUBLIC_URL or "").strip():
                callback_url = (
                    f"{settings.API_PUBLIC_URL.rstrip('/')}"
                    f"{settings.API_V1_PREFIX}/payments/chapa/webhook"
                )

    if amount is None or amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="amount must be greater than 0",
        )

    res = await service.initialize_payment(
        amount=amount,
        currency=body.currency,
        email=body.email,
        first_name=body.first_name,
        last_name=body.last_name,
        tx_ref=tx_ref,
        phone_number=body.phone_number,
        callback_url=callback_url,
        return_url=body.return_url,
    )
    if booking_record is not None and booking_customer_id is not None:
        await PaymentRepository(db).create_payment(
            booking_id=booking_record.id,
            customer_id=booking_customer_id,
            amount=booking_due_amount,
            payment_method="chapa",
            provider="chapa",
            provider_ref=tx_ref,
            currency=body.currency or "ETB",
            status="pending_payment",
        )
    return ChapaInitializeResponse.model_validate(res)


@router.post(
    "/chapa/verify",
    summary="Verify Chapa payment transaction and apply booking/wallet/activation fulfillment",
)
async def chapa_verify(
    body: ChapaVerifyBody,
    ctx: RequireAuth,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> dict[str, Any]:
    purpose_clean = (body.purpose or "booking").strip().lower()
    if purpose_clean in {"gateway", "verify", "raw"}:
        return await service.verify_chapa_tx(tx_ref=body.tx_ref)
    return await PaymentService(db).verify_and_apply(
        ctx=ctx,
        tx_ref=body.tx_ref,
        purpose=purpose_clean,
        booking_id=body.booking_id,
        remaining_balance=body.remaining_balance,
        extra_payment=body.extra_payment,
        http=service.chapa_http,
    )


@router.post(
    "/chapa/webhook",
    summary="Chapa server-to-server payment webhook",
)
async def chapa_webhook(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> dict[str, Any]:
    raw_body = await request.body()
    sig = request.headers.get("x-chapa-signature") or request.headers.get("chapa-signature")
    secret_key = (settings.CHAPA_WEBHOOK_SECRET or settings.CHAPA_SECRET_KEY or "").strip()
    if secret_key and not chapa_client.verify_webhook_signature(raw_body, sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Chapa webhook signature",
        )

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")

    tx_ref = str(
        payload.get("tx_ref") or payload.get("trx_ref") or payload.get("reference") or ""
    ).strip()
    if not tx_ref:
        return {"status": "ignored"}

    status_val = str(payload.get("status") or payload.get("event") or "").strip().lower()
    payment_repo = PaymentRepository(db)
    if status_val in {"failed", "cancelled", "canceled"}:
        await payment_repo.mark_cancelled_by_ref(tx_ref)
        return {"status": "cancelled", "tx_ref": tx_ref}

    chapa = await chapa_client.verify_tx_ref(tx_ref, http=service.chapa_http)
    pay = await payment_repo.get_by_provider_ref(chapa.tx_ref)
    if pay is None or pay.booking_id is None:
        return {"status": "ignored", "tx_ref": chapa.tx_ref}

    booking = await MobileBookingRepository(db).get_booking_entity(pay.booking_id)
    if booking is None:
        return {"status": "ignored", "tx_ref": chapa.tx_ref}

    rem, ext = infer_booking_phase(booking, chapa.tx_ref)
    return await PaymentService(db).apply_booking_payment(
        booking=booking,
        customer_id=pay.customer_id,
        tx_ref=chapa.tx_ref,
        paid_amount=chapa.amount,
        currency=chapa.currency or "ETB",
        payment_method="chapa",
        provider="chapa",
        remaining_balance=rem,
        extra_payment=ext,
        enforce_expected=True,
    )


@router.post(
    "/telebirr/initialize",
    response_model=TelebirrInitializeResponse,
    summary="Initialize Telebirr H5 or SuperApp checkout",
)
async def initialize_telebirr_payment(
    body: TelebirrInitializeRequest,
    ctx: RequireAuth,
    service: Annotated[TelebirrPaymentService, Depends(get_telebirr_payment_service)],
) -> TelebirrInitializeResponse:
    mode = "miniapp" if (body.mode or "").strip().lower() == "miniapp" else "h5"
    res = await service.initialize_checkout(
        ctx=ctx,
        amount=body.amount,
        purpose=body.purpose,
        return_url=body.return_url,
        return_path=body.return_path,
        web_base_url=body.web_base_url,
        mode=mode,  # type: ignore[arg-type]
        provider_id=body.provider_id,
        booking_id=body.booking_id,
        service_id=body.service_id,
        remaining_balance=body.remaining_balance,
        extra_payment=body.extra_payment,
    )
    return TelebirrInitializeResponse.model_validate(res)


@router.post(
    "/telebirr/notify",
    summary="Telebirr server-to-server payment notification",
)
async def telebirr_notify(
    request: Request,
    service: Annotated[TelebirrPaymentService, Depends(get_telebirr_payment_service)],
) -> Any:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            content={"success": False, "message": "Invalid JSON"},
            status_code=400,
        )
    if not isinstance(payload, dict):
        return JSONResponse(
            content={"success": False, "message": "Invalid JSON"},
            status_code=400,
        )
    body, code = await service.handle_notify(payload)
    return JSONResponse(content=body, status_code=code)


@router.post(
    "/telebirr/verify",
    summary="Verify Telebirr payment via queryOrder and fulfill by purpose",
)
async def telebirr_verify(
    body: TelebirrVerifyRequest,
    ctx: RequireAuth,
    service: Annotated[TelebirrPaymentService, Depends(get_telebirr_payment_service)],
) -> dict[str, Any]:
    return await service.verify(
        ctx=ctx,
        tx_ref=body.tx_ref,
        purpose=body.purpose,
        amount=body.amount,
        account_type=body.account_type,
        provider_id=body.provider_id,
        booking_id=body.booking_id,
        service_id=body.service_id,
        tier_max=body.tier_max,
        remaining_balance=body.remaining_balance,
        extra_payment=body.extra_payment,
    )


@router.post(
    "/bookings/{booking_id}/complete",
    response_model=PaymentWriteResult,
    summary="Provider completion payout",
)
async def complete_booking(
    booking_id: UUID,
    ctx: RequireProvider,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PaymentWriteResult:
    result = await PaymentService(db).complete_booking_payout(ctx=ctx, booking_id=booking_id)
    return PaymentWriteResult.model_validate(result)


@router.post(
    "/bookings/{booking_id}/refund",
    response_model=PaymentWriteResult,
    summary="Cancel/decline refund",
)
async def refund_booking(
    booking_id: UUID,
    ctx: RequireAuth,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PaymentWriteResult:
    result = await PaymentService(db).refund_booking(ctx=ctx, booking_id=booking_id)
    return PaymentWriteResult.model_validate(result)
