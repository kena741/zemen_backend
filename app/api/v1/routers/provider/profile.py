"""Provider profile and lookup endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.v1.routers.provider.deps import get_provider_profile_service
from app.api.v1.schemas.provider.profile import ProviderOut, ProviderPatch
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderProfileService

router = APIRouter(prefix="/providers", tags=["Provider Profile"])


@router.get(
    "/me",
    response_model=ProviderOut,
    operation_id="providers_get_me",
    summary="Get authenticated provider profile",
)
async def get_my_provider_profile(
    ctx: RequireProvider,
    service: Annotated[ProviderProfileService, Depends(get_provider_profile_service)],
) -> ProviderOut:
    assert ctx.provider_id is not None
    provider = await service.get_profile(ctx.provider_id)
    return ProviderOut.model_validate(provider)


@router.put(
    "/me",
    response_model=ProviderOut,
    operation_id="providers_update_me",
    summary="Update authenticated provider profile",
)
async def update_my_provider_profile(
    body: ProviderPatch,
    ctx: RequireProvider,
    service: Annotated[ProviderProfileService, Depends(get_provider_profile_service)],
) -> ProviderOut:
    assert ctx.provider_id is not None
    updated = await service.update_profile(
        provider_id=ctx.provider_id,
        patch=body.model_dump(exclude_unset=True),
    )
    return ProviderOut.model_validate(updated)


@router.delete(
    "/me",
    response_model=ProviderOut,
    operation_id="providers_archive_me",
    summary="Archive authenticated provider profile",
)
async def archive_my_provider_profile(
    ctx: RequireProvider,
    service: Annotated[ProviderProfileService, Depends(get_provider_profile_service)],
) -> ProviderOut:
    assert ctx.provider_id is not None
    archived = await service.archive_profile(ctx.provider_id)
    return ProviderOut.model_validate(archived)


@router.get(
    "",
    response_model=ProviderOut,
    operation_id="providers_lookup",
    summary="Lookup public provider profile by ID or phone number",
)
async def lookup_provider(
    service: Annotated[ProviderProfileService, Depends(get_provider_profile_service)],
    provider_id: UUID | None = Query(default=None, alias="providerId"),
    phone: str | None = Query(default=None, min_length=4),
) -> ProviderOut:
    provider = await service.lookup_profile(provider_id=provider_id, phone=phone)
    return ProviderOut.model_validate(provider)
