"""Provider service management CRUD endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.provider.deps import get_provider_service_management
from app.api.v1.schemas.provider.services import ServiceCreate, ServiceOut, ServicePatch
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderServiceManagementService

router = APIRouter(prefix="/providers", tags=["Provider Services"])


@router.get(
    "/me/services",
    response_model=list[ServiceOut],
    operation_id="providers_list_services",
    summary="List services owned by the authenticated provider",
)
async def list_my_services(
    ctx: RequireProvider,
    service: Annotated[ProviderServiceManagementService, Depends(get_provider_service_management)],
    include_archived: bool = Query(False, alias="includeArchived"),
) -> list[ServiceOut]:
    assert ctx.provider_id is not None
    rows = await service.list_provider_services(
        provider_id=ctx.provider_id,
        include_archived=include_archived,
    )
    return [ServiceOut.model_validate(r) for r in rows]


@router.post(
    "/me/services",
    response_model=ServiceOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="providers_create_service",
    summary="Create a new service offering for the authenticated provider",
)
async def create_my_service(
    body: ServiceCreate,
    ctx: RequireProvider,
    service: Annotated[ProviderServiceManagementService, Depends(get_provider_service_management)],
) -> ServiceOut:
    assert ctx.provider_id is not None
    created = await service.create_service(
        provider_id=ctx.provider_id,
        data=body.model_dump(exclude_unset=True),
    )
    return ServiceOut.model_validate(created)


@router.get(
    "/me/services/{service_id}",
    response_model=ServiceOut,
    operation_id="providers_get_service",
    summary="Get single service owned by the authenticated provider",
)
async def get_my_service(
    service_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderServiceManagementService, Depends(get_provider_service_management)],
) -> ServiceOut:
    assert ctx.provider_id is not None
    item = await service.get_service(provider_id=ctx.provider_id, service_id=service_id)
    return ServiceOut.model_validate(item)


@router.patch(
    "/me/services/{service_id}",
    response_model=ServiceOut,
    operation_id="providers_update_service",
    summary="Update single service owned by the authenticated provider",
)
async def update_my_service(
    service_id: UUID,
    body: ServicePatch,
    ctx: RequireProvider,
    service: Annotated[ProviderServiceManagementService, Depends(get_provider_service_management)],
) -> ServiceOut:
    assert ctx.provider_id is not None
    updated = await service.update_service(
        provider_id=ctx.provider_id,
        service_id=service_id,
        patch=body.model_dump(exclude_unset=True),
    )
    return ServiceOut.model_validate(updated)


@router.delete(
    "/me/services/{service_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="providers_delete_service",
    summary="Delete service owned by provider",
)
async def delete_my_service(
    service_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderServiceManagementService, Depends(get_provider_service_management)],
) -> None:
    assert ctx.provider_id is not None
    await service.delete_service(provider_id=ctx.provider_id, service_id=service_id)
