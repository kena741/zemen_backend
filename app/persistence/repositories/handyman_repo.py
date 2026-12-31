"""Repository for Handyman staff persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update

from app.core.utils.phone import get_phone_search_variants, normalize_ethiopian_phone
from app.domain.provider import HandymanDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.booking import BookedService
from app.persistence.sqlalchemy.models.identity import Handyman


class HandymanRepository(BaseRepository[Handyman, HandymanDomain]):
    model = Handyman

    def to_domain(self, entity: Handyman) -> HandymanDomain:
        is_act = (
            entity.is_active
            if entity.is_active is not None
            else (entity.active if entity.active is not None else True)
        )
        return HandymanDomain(
            id=entity.id,
            provider_id=entity.provider_id,
            user_id=entity.user_id,
            first_name=entity.first_name,
            last_name=entity.last_name,
            email=entity.email,
            phone_number=entity.phone_number,
            user_name=entity.user_name,
            profile_image=entity.profile_image,
            active=is_act,
            is_active=is_act,
            created_at=entity.created_at,
            user_type=entity.user_type,
            category=entity.category,
            sub_category=entity.sub_category,
            category_id=entity.category_id,
            sub_category_id=entity.sub_category_id,
            country_code=entity.country_code,
            address=entity.address,
            slug=entity.slug,
            fcm_token=entity.fcm_token,
        )

    def to_model(self, domain: HandymanDomain) -> Handyman:
        now = datetime.now(timezone.utc)
        is_act = domain.is_active if domain.is_active is not None else domain.active
        return Handyman(
            id=domain.id,
            provider_id=domain.provider_id,
            user_id=domain.user_id,
            first_name=domain.first_name,
            last_name=domain.last_name,
            email=domain.email.lower().strip() if domain.email else None,
            phone_number=domain.phone_number,
            user_name=domain.user_name,
            profile_image=domain.profile_image,
            active=is_act,
            is_active=is_act,
            created_at=domain.created_at or now,
            user_type=domain.user_type,
            category=domain.category,
            sub_category=domain.sub_category,
            category_id=domain.category_id,
            sub_category_id=domain.sub_category_id,
            country_code=domain.country_code,
            address=domain.address,
            slug=domain.slug,
            fcm_token=domain.fcm_token,
        )

    async def get_by_user_id(self, user_id: UUID) -> HandymanDomain | None:
        stmt = select(self.model).where(self.model.user_id == user_id)
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        return self.to_domain(entity) if entity else None

    async def get_by_phone(self, phone: str) -> HandymanDomain | None:
        variants = get_phone_search_variants(phone)
        stmt = select(self.model).where(self.model.phone_number.in_(variants))
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        return self.to_domain(entity) if entity else None

    async def get_owned_by_id(
        self, handyman_id: UUID, provider_id: UUID
    ) -> HandymanDomain | None:
        stmt = (
            select(self.model)
            .where(self.model.id == handyman_id)
            .where(self.model.provider_id == provider_id)
        )
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        return self.to_domain(entity) if entity else None

    async def list_by_provider(
        self,
        provider_id: UUID,
        *,
        active: bool | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[HandymanDomain]:
        stmt = select(self.model).where(self.model.provider_id == provider_id)
        if active is not None:
            stmt = stmt.where(
                func.coalesce(self.model.is_active, self.model.active, True) == active
            )
        stmt = (
            stmt.order_by(self.model.created_at.desc().nulls_last())
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return [self.to_domain(r) for r in res.scalars().all()]

    async def exists_by_phone_for_provider(
        self,
        provider_id: UUID,
        phone: str,
        *,
        exclude_id: UUID | None = None,
    ) -> bool:
        variants = get_phone_search_variants(phone)
        stmt = (
            select(1)
            .select_from(self.model)
            .where(self.model.provider_id == provider_id)
            .where(self.model.phone_number.in_(variants))
        )
        if exclude_id is not None:
            stmt = stmt.where(self.model.id != exclude_id)
        stmt = stmt.limit(1)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none() is not None

    async def has_assigned_bookings(self, handyman_id: UUID) -> bool:
        stmt = (
            select(1)
            .select_from(BookedService)
            .where(BookedService.handyman_id == handyman_id)
            .limit(1)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none() is not None

    async def create_handyman(self, domain: HandymanDomain) -> HandymanDomain:
        entity = self.to_model(domain)
        self.session.add(entity)
        await self.session.flush()
        return self.to_domain(entity)

    async def update_handyman(
        self,
        handyman_id: UUID,
        provider_id: UUID,
        values: dict[str, Any],
    ) -> HandymanDomain | None:
        clean = {k: v for k, v in values.items() if hasattr(self.model, k) and v is not None}
        if "phone_number" in clean:
            clean["phone_number"] = normalize_ethiopian_phone(clean["phone_number"])
        if "email" in clean:
            clean["email"] = str(clean["email"]).lower().strip()
        if "is_active" in clean or "active" in clean:
            resolved_active = bool(
                clean["is_active"] if "is_active" in clean else clean["active"]
            )
            clean["active"] = resolved_active
            clean["is_active"] = resolved_active

        if not clean:
            return await self.get_owned_by_id(handyman_id, provider_id)

        stmt = (
            update(self.model)
            .where(self.model.id == handyman_id)
            .where(self.model.provider_id == provider_id)
            .values(**clean)
            .returning(self.model)
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        updated = res.scalar_one_or_none()
        return self.to_domain(updated) if updated else None

    async def delete_handyman(self, handyman_id: UUID, provider_id: UUID) -> bool:
        stmt = (
            delete(self.model)
            .where(self.model.id == handyman_id)
            .where(self.model.provider_id == provider_id)
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        return bool(res.rowcount and res.rowcount > 0)
