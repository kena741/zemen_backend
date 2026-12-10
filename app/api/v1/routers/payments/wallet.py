"""Wallet top-up fulfillment routes under /payments."""

from __future__ import annotations

import hashlib
import hmac
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.payments import WalletTopupVerifyRequest
from app.config import settings
from app.core.services.payment_service import PaymentService
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(tags=["Wallet Payments"])


@router.post(
    "/wallet/topup",
    summary="Credit wallet after confirmed gateway top-up (Telebirr via signed skip)",
)
async def wallet_topup(
    body: WalletTopupVerifyRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    if not body.skip_gateway_verify:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="skipGatewayVerify is required (gateway confirm happens on the web app)",
        )
    if body.user_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="userId is required")
    secret = (settings.PAYMENT_CONFIRM_SECRET or "").strip()
    provided = (request.headers.get("x-zemen-pay-sig") or "").strip()
    if not secret or not provided:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Payment confirm signature required",
        )
    account = (body.account_type or "customer").strip().lower()
    amt = f"{float(body.amount):.2f}"
    # Include userId so Telebirr return can credit without a browser session JWT.
    payload = f"{body.tx_ref}:{account}:{amt}:{body.user_id}"
    expected = hmac.new(
        secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid payment confirm signature",
        )

    return await PaymentService(db).credit_wallet_topup(
        user_id=body.user_id,
        tx_ref=body.tx_ref,
        amount=Decimal(amt),
        account_type=account,
        payment_type="telebirr",
    )
