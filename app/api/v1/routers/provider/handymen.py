"""Provider handyman personnel CRUD endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.provider.deps import get_provider_handymen_service
from app.api.v1.schemas.provider.handymen import (
    HandymanCreate,
    HandymanOut,
    HandymanPatch,
)
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderHandymenService

router = APIRouter(prefix="/providers", tags=["Provider Handymen"])


@router.get(
    "/me/handymen",
    response_model=list[HandymanOut],
    operation_id="providers_list_handymen",
    summary="List handymen belonging to the authenticated provider",
)
async def list_my_handymen(
    ctx: RequireProvider,
    service: Annotated[ProviderHandymenService, Depends(get_provider_handymen_service)],
    active: bool | None = Query(default=None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[HandymanOut]:
    assert ctx.provider_id is not None
    rows = await service.list_handymen(
        ctx.provider_id,
        active=active,
        offset=offset,
        limit=limit,
    )
    return [HandymanOut.model_validate(r) for r in rows]


@router.post(
    "/me/handymen",
    response_model=HandymanOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="providers_create_handyman",
    summary="Create handyman personnel for the authenticated provider",
)
async def create_my_handyman(
    body: HandymanCreate,
    ctx: RequireProvider,
    service: Annotated[ProviderHandymenService, Depends(get_provider_handymen_service)],
) -> HandymanOut:
    assert ctx.provider_id is not None
    created = await service.create_handyman(
        provider_id=ctx.provider_id,
        data=body.model_dump(exclude_unset=True),
    )
    return HandymanOut.model_validate(created)


@router.get(
    "/me/handymen/{handyman_id}",
    response_model=HandymanOut,
    operation_id="providers_get_handyman",
    summary="Get single handyman personnel owned by provider",
)
async def get_my_handyman(
    handyman_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderHandymenService, Depends(get_provider_handymen_service)],
) -> HandymanOut:
    assert ctx.provider_id is not None
    item = await service.get_handyman(ctx.provider_id, handyman_id)
    return HandymanOut.model_validate(item)


@router.patch(
    "/me/handymen/{handyman_id}",
    response_model=HandymanOut,
    operation_id="providers_update_handyman",
    summary="Update single handyman personnel",
)
async def update_my_handyman(
    handyman_id: UUID,
    body: HandymanPatch,
    ctx: RequireProvider,
    service: Annotated[ProviderHandymenService, Depends(get_provider_handymen_service)],
) -> HandymanOut:
    assert ctx.provider_id is not None
    updated = await service.update_handyman(
        provider_id=ctx.provider_id,
        handyman_id=handyman_id,
        patch=body.model_dump(exclude_unset=True),
    )
    return HandymanOut.model_validate(updated)


@router.delete(
    "/me/handymen/{handyman_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="providers_delete_handyman",
    summary="Delete handyman personnel",
)
async def delete_my_handyman(
    handyman_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderHandymenService, Depends(get_provider_handymen_service)],
) -> None:
    assert ctx.provider_id is not None
    await service.delete_handyman(ctx.provider_id, handyman_id)
