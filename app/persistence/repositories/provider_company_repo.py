"""Repository for Company profiles linked to providers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, select

from app.domain.provider import CompanyDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.identity import Company


class ProviderCompanyRepository(BaseRepository[Company, CompanyDomain]):
    model = Company

    def to_domain(self, entity: Company) -> CompanyDomain:
        return CompanyDomain(
            id=entity.id,
            provider_id=entity.provider_id,
            name=entity.name,
            website=entity.website,
            company_name=entity.company_name,
            industry=entity.industry,
            company_size=entity.company_size,
            headquarters=entity.headquarters,
            founded=entity.founded,
            profile_bio=entity.profile_bio,
            banner_image=entity.banner_image,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    async def get_by_provider_id(self, provider_id: UUID) -> CompanyDomain | None:
        stmt = select(self.model).where(self.model.provider_id == provider_id)
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        return self.to_domain(entity) if entity else None

    async def create_company(self, provider_id: UUID, values: dict[str, Any]) -> CompanyDomain:
        now = datetime.now(timezone.utc)
        name = values.get("name") or values.get("company_name") or "Company"
        new_entity = Company(
            id=uuid4(),
            provider_id=provider_id,
            name=name,
            website=values.get("website"),
            company_name=values.get("company_name"),
            industry=values.get("industry"),
            company_size=values.get("company_size"),
            headquarters=values.get("headquarters"),
            founded=values.get("founded"),
            profile_bio=values.get("profile_bio"),
            banner_image=values.get("banner_image"),
            created_at=now,
            updated_at=now,
        )
        self.session.add(new_entity)
        await self.session.flush()
        return self.to_domain(new_entity)

    async def update_company(self, provider_id: UUID, values: dict[str, Any]) -> CompanyDomain | None:
        stmt = select(self.model).where(self.model.provider_id == provider_id)
        res = await self.session.execute(stmt)
        existing = res.scalar_one_or_none()
        if existing is None:
            return None

        for k, v in values.items():
            if hasattr(existing, k):
                setattr(existing, k, v)
        existing.updated_at = datetime.now(timezone.utc)
        await self.session.flush()
        return self.to_domain(existing)

    async def upsert_company(self, provider_id: UUID, values: dict[str, Any]) -> CompanyDomain:
        updated = await self.update_company(provider_id, values)
        if updated is not None:
            return updated
        return await self.create_company(provider_id, values)

    async def delete_by_provider_id(self, provider_id: UUID) -> bool:
        stmt = delete(self.model).where(self.model.provider_id == provider_id)
        res = await self.session.execute(stmt)
        await self.session.flush()
        return bool(res.rowcount and res.rowcount > 0)
