"""Shared FastAPI dependencies for provider routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.services.provider import (
    ProviderCompanyService,
    ProviderProfileService,
)
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.deps import get_db


def get_provider_profile_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderProfileService:
    return ProviderProfileService(provider_repo=ProviderRepository(db))


def get_provider_company_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderCompanyService:
    return ProviderCompanyService(company_repo=ProviderCompanyRepository(db))
