"""Core service for provider company profile CRUD."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.domain.exceptions.provider import (
    CompanyAlreadyExistsError,
    CompanyNotFoundError,
    CompanyValidationError,
)
from app.domain.provider import CompanyDomain
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository


class ProviderCompanyService:
    """Service managing a provider's 1-to-1 company profile."""

    def __init__(self, company_repo: ProviderCompanyRepository) -> None:
        self.company_repo = company_repo

    @staticmethod
    def _extract_name(data: dict[str, Any]) -> str:
        return str(data.get("name") or data.get("company_name") or "").strip()

    async def get_company(self, provider_id: UUID) -> CompanyDomain | None:
        return await self.company_repo.get_by_provider_id(provider_id)

    async def create_company(self, provider_id: UUID, data: dict[str, Any]) -> CompanyDomain:
        existing = await self.company_repo.get_by_provider_id(provider_id)
        if existing is not None:
            raise CompanyAlreadyExistsError(provider_id)

        if not self._extract_name(data):
            raise CompanyValidationError("Company name is required.")

        return await self.company_repo.create_company(provider_id, data)

    async def update_company(self, provider_id: UUID, data: dict[str, Any]) -> CompanyDomain:
        existing = await self.company_repo.get_by_provider_id(provider_id)
        if existing is None:
            if not self._extract_name(data):
                raise CompanyValidationError("Company name is required.")
            return await self.company_repo.create_company(provider_id, data)

        updated = await self.company_repo.update_company(provider_id, data)
        assert updated is not None
        return updated

    async def delete_company(self, provider_id: UUID) -> None:
        deleted = await self.company_repo.delete_by_provider_id(provider_id)
        if not deleted:
            raise CompanyNotFoundError(provider_id)
