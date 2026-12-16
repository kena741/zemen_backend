"""Provider service-tier plans, activation, and featured listing payment routes."""

from __future__ import annotations

import hashlib
import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.v1.routers.payments.deps import get_chapa_payment_service, request_base_url
from app.api.v1.schemas.payments import (
    ActivationVerifyRequest,
    ChapaInitializeResponse,
    FeaturedPaymentVerifyRequest,
    SubscriptionPlanOut,
    TierPaymentVerifyRequest,
    TierPurchaseInitiateRequest,
)
from app.config import settings
from app.core.security.deps import RequireProvider
from app.core.services.chapa_payment_service import ChapaPaymentService

router = APIRouter(tags=["Service Tier Payments"])


@router.get(
    "/plans",
    response_model=list[SubscriptionPlanOut],
    summary="List available provider subscription plans",
)
async def list_subscription_plans(
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> list[SubscriptionPlanOut]:
    plans = await service.list_subscription_plans()
    return [SubscriptionPlanOut.model_validate(p) for p in plans]


@router.post(
    "/service-tier/initiate",
    response_model=ChapaInitializeResponse,
    summary="Initiate provider service tier upgrade checkout session",
)
async def initiate_service_tier_purchase(
    request: Request,
    body: TierPurchaseInitiateRequest,
    ctx: RequireProvider,
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> ChapaInitializeResponse:
    assert ctx.provider_id is not None
    res = await service.initiate_tier_purchase(
        provider_id=ctx.provider_id,
        plan_id=body.plan_id,
        tier_max=body.tier_max,
        callback_url=body.callback_url,
        return_url=body.return_url,
        api_base=request_base_url(request),
    )
    return ChapaInitializeResponse.model_validate(res)


@router.post(
    "/service-tier/verify",
    summary="Verify provider service tier upgrade payment",
)
async def verify_service_tier_payment(
    body: TierPaymentVerifyRequest,
    request: Request,
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> dict[str, Any]:
    skip = bool(body.skip_gateway_verify)
    if skip:
        secret = (settings.PAYMENT_CONFIRM_SECRET or "").strip()
        provided = (request.headers.get("x-zemen-pay-sig") or "").strip()
        if not secret or not provided:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Payment confirm signature required",
            )
        tier = "" if body.tier_max is None else str(body.tier_max)
        amt = "" if body.amount is None else f"{float(body.amount):.2f}"
        payload = f"{body.tx_ref}:{body.provider_id}:{tier}:{amt}"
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

    return await service.verify_service_tier_payment(
        tx_ref=body.tx_ref,
        provider_id=body.provider_id,
        amount=body.amount,
        target_tier=body.tier_max,
        skip_gateway_verify=skip,
    )


@router.post(
    "/provider-activation/verify",
    summary="Verify provider onboarding activation fee payment",
)
async def verify_provider_activation(
    body: ActivationVerifyRequest,
    ctx: RequireProvider,
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> dict[str, Any]:
    if ctx.provider_id != body.provider_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return await service.verify_provider_activation(
        tx_ref=body.tx_ref,
        provider_id=body.provider_id,
        amount=body.amount,
    )


@router.post(
    "/featured-request/verify",
    summary="Verify service featured placement payment",
)
async def verify_featured_request_payment(
    body: FeaturedPaymentVerifyRequest,
    ctx: RequireProvider,
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> dict[str, Any]:
    if ctx.provider_id != body.provider_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return await service.verify_featured_request_payment(
        tx_ref=body.tx_ref,
        provider_id=body.provider_id,
        service_id=body.service_id,
        amount=body.amount,
    )
