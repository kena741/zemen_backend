"""Core service for provider profile operations."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.domain.exceptions.base import ValidationError
from app.domain.exceptions.provider import (
    InvalidProviderPhoneError,
    ProviderNotFoundError,
)
from app.domain.provider import ProviderDomain
from app.persistence.repositories.provider_repo import ProviderRepository


class ProviderProfileService:
    """Service managing provider profile retrieval, updates, and archival."""

    def __init__(self, provider_repo: ProviderRepository) -> None:
        self.provider_repo = provider_repo

    async def get_profile(self, provider_id: UUID) -> ProviderDomain:
        provider = await self.provider_repo.get_by_id(provider_id)
        if not provider:
            raise ProviderNotFoundError(provider_id)
        return provider

    async def get_profile_by_phone(self, phone: str) -> ProviderDomain:
        cleaned = phone.strip()
        if not cleaned:
            raise InvalidProviderPhoneError("Phone number must not be empty.")
        provider = await self.provider_repo.get_by_phone(cleaned)
        if not provider:
            raise ProviderNotFoundError(cleaned, by="phone")
        return provider

    async def lookup_profile(
        self,
        *,
        provider_id: UUID | None = None,
        phone: str | None = None,
    ) -> ProviderDomain:
        if provider_id is not None:
            return await self.get_profile(provider_id)
        if phone is not None:
            return await self.get_profile_by_phone(phone)
        raise ValidationError("Provide either 'providerId' or 'phone' query parameter.")

    async def update_profile(self, provider_id: UUID, patch: dict[str, Any]) -> ProviderDomain:
        clean_patch = {k: v for k, v in patch.items() if v is not None}
        updated = await self.provider_repo.update_provider(provider_id, clean_patch)
        if not updated:
            raise ProviderNotFoundError(provider_id)
        return updated

    async def archive_profile(self, provider_id: UUID) -> ProviderDomain:
        archived = await self.provider_repo.archive(provider_id, True)
        if not archived:
            raise ProviderNotFoundError(provider_id)
        return archived
