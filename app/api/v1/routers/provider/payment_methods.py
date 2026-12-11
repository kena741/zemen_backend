"""Provider payout payment method CRUD endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.provider.deps import get_provider_payment_methods_service
from app.api.v1.schemas.provider.payment_methods import (
    PaymentMethodOut,
    PaymentMethodPatch,
    PaymentMethodUpsert,
)
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderPaymentMethodsService

router = APIRouter(prefix="/providers", tags=["Provider Payment Methods"])


@router.get(
    "/me/payment-methods",
    response_model=list[PaymentMethodOut],
    operation_id="providers_list_payment_methods",
    summary="List payout payment methods for the authenticated provider",
)
async def list_my_payment_methods(
    ctx: RequireProvider,
    service: Annotated[
        ProviderPaymentMethodsService,
        Depends(get_provider_payment_methods_service),
    ],
    is_active: bool | None = Query(default=None, alias="isActive"),
) -> list[PaymentMethodOut]:
    assert ctx.provider_id is not None
    rows = await service.list_payment_methods(ctx.provider_id, is_active=is_active)
    return [PaymentMethodOut.model_validate(r) for r in rows]


@router.get(
    "/me/payment-methods/{method_id}",
    response_model=PaymentMethodOut,
    operation_id="providers_get_payment_method",
    summary="Get single payout payment method owned by provider",
)
async def get_my_payment_method(
    method_id: UUID,
    ctx: RequireProvider,
    service: Annotated[
        ProviderPaymentMethodsService,
        Depends(get_provider_payment_methods_service),
    ],
) -> PaymentMethodOut:
    assert ctx.provider_id is not None
    item = await service.get_payment_method(ctx.provider_id, method_id)
    return PaymentMethodOut.model_validate(item)


@router.put(
    "/me/payment-methods",
    response_model=PaymentMethodOut,
    operation_id="providers_upsert_payment_method",
    summary="Create or update a payout payment method for the authenticated provider",
)
async def upsert_my_payment_method(
    body: PaymentMethodUpsert,
    ctx: RequireProvider,
    service: Annotated[
        ProviderPaymentMethodsService,
        Depends(get_provider_payment_methods_service),
    ],
) -> PaymentMethodOut:
    assert ctx.provider_id is not None
    row = await service.upsert_payment_method(
        provider_id=ctx.provider_id,
        data=body.model_dump(exclude_unset=True),
    )
    return PaymentMethodOut.model_validate(row)


@router.patch(
    "/me/payment-methods/{method_id}",
    response_model=PaymentMethodOut,
    operation_id="providers_patch_payment_method",
    summary="Update a payout payment method owned by provider",
)
async def patch_my_payment_method(
    method_id: UUID,
    body: PaymentMethodPatch,
    ctx: RequireProvider,
    service: Annotated[
        ProviderPaymentMethodsService,
        Depends(get_provider_payment_methods_service),
    ],
) -> PaymentMethodOut:
    assert ctx.provider_id is not None
    row = await service.update_payment_method(
        provider_id=ctx.provider_id,
        method_id=method_id,
        patch=body.model_dump(exclude_unset=True),
    )
    return PaymentMethodOut.model_validate(row)


@router.delete(
    "/me/payment-methods/{method_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="providers_delete_payment_method",
    summary="Delete a payout payment method owned by provider",
)
async def delete_my_payment_method(
    method_id: UUID,
    ctx: RequireProvider,
    service: Annotated[
        ProviderPaymentMethodsService,
        Depends(get_provider_payment_methods_service),
    ],
) -> None:
    assert ctx.provider_id is not None
    await service.delete_payment_method(ctx.provider_id, method_id)
