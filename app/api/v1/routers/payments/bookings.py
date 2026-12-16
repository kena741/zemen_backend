"""Booking payment gateway checkout, verification, completion payout, and refund endpoints."""

from __future__ import annotations

import logging
import secrets
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.routers.payments.deps import (
    get_chapa_payment_service,
    get_telebirr_payment_service,
    request_base_url,
)
from app.api.v1.routers.payments.chapa_return_page import render_chapa_return_page
from app.api.v1.schemas.payments import (
    ChapaConfirmByRefRequest,
    ChapaInitializeRequest,
    ChapaInitializeResponse,
    ChapaVerifyBody,
    PaymentWriteResult,
    TelebirrInitializeRequest,
    TelebirrInitializeResponse,
    TelebirrVerifyRequest,
)
from app.config import EnvironmentOptions, settings
from app.core.security.deps import RequireAuth, RequireProvider
from app.core.services import chapa_client
from app.core.services.chapa_fee import ChapaCharge, chapa_charge
from app.core.services.chapa_payment_service import ChapaPaymentService
from app.core.services.payment_service import PaymentService
from app.core.services.payment_service.chapa_confirm import (
    WALLET_TOPUP_METHOD,
    ChapaConfirmService,
)
from app.core.services.telebirr_payment_service import TelebirrPaymentService
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.sqlalchemy.deps import get_db

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Booking Payments"])


@router.post(
    "/chapa/initialize",
    response_model=ChapaInitializeResponse,
    summary="Initialize hosted checkout session with Chapa API",
)
async def initialize_chapa_payment(
    request: Request,
    body: ChapaInitializeRequest,
    ctx: RequireAuth,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> ChapaInitializeResponse:
    amount = Decimal(str(body.amount)) if body.amount is not None else None
    currency = body.currency or "ETB"
    tx_ref = (body.tx_ref or "").strip() or None
    purpose_clean = (body.purpose or ("booking" if body.booking_id else "")).strip().lower()
    payment_repo = PaymentRepository(db)
    if tx_ref and await payment_repo.get_by_provider_ref(tx_ref) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tx_ref already used")

    # What confirming this payment will settle; None when the caller settles it itself.
    pending: dict[str, Any] | None = None
    customization: dict[str, str] | None = None
    if purpose_clean == "booking" or body.booking_id is not None:
        if body.booking_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="bookingId is required for booking payment",
            )
        payment_service = PaymentService(db)
        booking = await payment_service.booking_payments.get_owned_booking(body.booking_id, ctx)
        is_top_up = body.remaining_balance or body.extra_payment
        if booking.payment_completed is True and not is_top_up:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking already paid")

        amount, _ = await payment_service.resolve_booking_due(
            booking,
            remaining_balance=body.remaining_balance,
            extra_payment=body.extra_payment,
        )
        if amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No payment due for booking",
            )
        phase = "ext" if body.extra_payment else ("rem" if body.remaining_balance else "init")
        tx_ref = tx_ref or f"bkg-{body.booking_id.hex[:8]}-{phase}-{secrets.token_hex(8)}"
        customer_id = booking.customer_id or ctx.customer_id
        if customer_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Customer not resolved for booking payment",
            )
        pending = {
            "booking_id": booking.id,
            "customer_id": customer_id,
            "payment_method": "chapa",
        }
        customization = {"title": "Zemen Booking", "description": "Service booking payment"}
    elif purpose_clean == "wallet" and ctx.customer_id is not None:
        tx_ref = tx_ref or f"wal-{ctx.customer_id.hex[:8]}-{secrets.token_hex(8)}"
        pending = {
            "booking_id": None,
            "customer_id": ctx.customer_id,
            "payment_method": WALLET_TOPUP_METHOD,
        }
        customization = {"title": "Zemen Wallet", "description": "Wallet top-up"}

    if amount is None or amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="amount must be greater than 0",
        )

    charge = ChapaCharge(base=amount, fee=Decimal("0"))
    meta: dict[str, Any] | None = None
    if pending is not None:
        currency = "ETB"
        charge = await chapa_charge(db, amount)
        meta = {
            "kind": purpose_clean or "booking",
            "booking_id": str(body.booking_id) if body.booking_id else None,
            "base_amount": float(charge.base),
            "fee_amount": float(charge.fee),
        }

    res = await service.initialize_payment(
        amount=charge.total,
        currency=currency,
        email=body.email,
        first_name=body.first_name,
        last_name=body.last_name,
        tx_ref=tx_ref,
        phone_number=body.phone_number,
        callback_url=body.callback_url,
        return_url=body.return_url,
        customization=customization,
        meta=meta,
        api_base=request_base_url(request),
    )
    if pending is not None:
        await payment_repo.create_payment(
            **pending,
            amount=charge.base,
            provider="chapa",
            provider_ref=tx_ref,
            currency=currency,
            status="pending_payment",
        )
    return ChapaInitializeResponse.model_validate(
        {
            **res,
            "amount": float(charge.total),
            "base_amount": float(charge.base),
            "fee_amount": float(charge.fee),
        }
    )


@router.post(
    "/chapa/confirm-by-ref",
    summary="Verify a Chapa payment with only its tx_ref and apply it once",
)
async def chapa_confirm_by_ref(
    body: ChapaConfirmByRefRequest,
    ctx: RequireAuth,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> dict[str, Any]:
    return await ChapaConfirmService(db).confirm(
        body.tx_ref.strip(), ctx=ctx, http=service.chapa_http
    )


@router.get(
    "/chapa/return",
    response_class=HTMLResponse,
    summary="Page customers land on after Chapa: confirms the payment, then opens the app",
)
async def chapa_return(
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
    tx_ref: str = "",
) -> HTMLResponse:
    ref = tx_ref.strip()
    if not chapa_client.is_valid_tx_ref(ref):
        return HTMLResponse(render_chapa_return_page(tx_ref="", paid=False))
    paid = False
    try:
        # A failed attempt must not leave half-applied changes to be committed.
        async with db.begin_nested():
            await ChapaConfirmService(db).confirm(ref, http=service.chapa_http)
        paid = True
    except HTTPException as exc:
        logger.info("Chapa return: tx_ref=%s not confirmed: %s", ref, exc.detail)
    except Exception:
        logger.exception("Chapa return: confirming tx_ref=%s failed", ref)
    return HTMLResponse(render_chapa_return_page(tx_ref=ref, paid=paid))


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
    has_secret = bool((settings.CHAPA_WEBHOOK_SECRET or settings.CHAPA_SECRET_KEY or "").strip())
    # Only a local server without a secret may take unsigned webhooks.
    unsigned_ok = not has_secret and settings.ENVIRONMENT == EnvironmentOptions.DEVELOPMENT
    if not unsigned_ok and not chapa_client.verify_webhook_headers(
        raw_body,
        x_chapa_signature=request.headers.get("x-chapa-signature"),
        chapa_signature=request.headers.get("chapa-signature"),
    ):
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
    # Chapa sends the fields either at the top level or under "data".
    if isinstance(payload.get("data"), dict):
        payload = {**payload, **payload["data"]}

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
    if status_val == "pending" or await payment_repo.get_by_provider_ref(tx_ref) is None:
        return {"status": "ignored", "tx_ref": tx_ref}

    return await ChapaConfirmService(db).confirm(tx_ref, http=service.chapa_http)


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
