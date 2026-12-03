"""Provider company CRUD endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.v1.routers.provider.deps import get_provider_company_service
from app.api.v1.schemas.provider.company import CompanyOut, CompanyWrite
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderCompanyService

router = APIRouter(prefix="/providers", tags=["Provider Company"])


@router.post(
    "/me/company",
    response_model=CompanyOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="providers_create_company",
    summary="Create provider company details",
)
async def create_provider_company(
    body: CompanyWrite,
    ctx: RequireProvider,
    service: Annotated[ProviderCompanyService, Depends(get_provider_company_service)],
) -> CompanyOut:
    assert ctx.provider_id is not None
    company = await service.create_company(
        provider_id=ctx.provider_id,
        data=body.model_dump(exclude_unset=True),
    )
    return CompanyOut.model_validate(company)


@router.get(
    "/me/company",
    response_model=CompanyOut | None,
    operation_id="providers_get_company",
    summary="Get provider company details",
)
async def get_provider_company(
    ctx: RequireProvider,
    service: Annotated[ProviderCompanyService, Depends(get_provider_company_service)],
) -> CompanyOut | None:
    assert ctx.provider_id is not None
    company = await service.get_company(ctx.provider_id)
    return CompanyOut.model_validate(company) if company else None


@router.put(
    "/me/company",
    response_model=CompanyOut,
    operation_id="providers_update_company",
    summary="Update or create provider company details",
)
async def update_provider_company(
    body: CompanyWrite,
    ctx: RequireProvider,
    service: Annotated[ProviderCompanyService, Depends(get_provider_company_service)],
) -> CompanyOut:
    assert ctx.provider_id is not None
    company = await service.update_company(
        provider_id=ctx.provider_id,
        data=body.model_dump(exclude_unset=True),
    )
    return CompanyOut.model_validate(company)


@router.delete(
    "/me/company",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="providers_delete_company",
    summary="Delete provider company details",
)
async def delete_provider_company(
    ctx: RequireProvider,
    service: Annotated[ProviderCompanyService, Depends(get_provider_company_service)],
) -> None:
    assert ctx.provider_id is not None
    await service.delete_company(ctx.provider_id)
