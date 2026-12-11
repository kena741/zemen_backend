"""Core service for provider handyman personnel CRUD."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from app.core.utils.phone import normalize_ethiopian_phone
from app.domain.exceptions.provider import (
    HandymanConflictError,
    HandymanNotFoundError,
    HandymanValidationError,
)
from app.domain.provider import HandymanDomain
from app.persistence.repositories.handyman_repo import HandymanRepository


class ProviderHandymenService:
    """Service coordinating provider-owned handyman personnel operations."""

    def __init__(self, handyman_repo: HandymanRepository) -> None:
        self.handyman_repo = handyman_repo

    async def list_handymen(
        self,
        provider_id: UUID,
        *,
        active: bool | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[HandymanDomain]:
        return await self.handyman_repo.list_by_provider(
            provider_id,
            active=active,
            offset=offset,
            limit=limit,
        )

    async def get_handyman(self, provider_id: UUID, handyman_id: UUID) -> HandymanDomain:
        handyman = await self.handyman_repo.get_owned_by_id(handyman_id, provider_id)
        if not handyman:
            raise HandymanNotFoundError(handyman_id)
        return handyman

    async def create_handyman(self, provider_id: UUID, data: dict[str, Any]) -> HandymanDomain:
        raw_phone = data.get("phone_number")
        phone = normalize_ethiopian_phone(raw_phone) if raw_phone else None
        if phone and await self.handyman_repo.exists_by_phone_for_provider(provider_id, phone):
            raise HandymanConflictError(
                f"A handyman with phone number '{phone}' already exists for this provider.",
                reason="handyman_phone_conflict",
            )

        raw_email = data.get("email")
        email = raw_email.lower().strip() if isinstance(raw_email, str) and raw_email.strip() else None

        if data.get("is_active") is not None:
            is_active = bool(data["is_active"])
        elif data.get("active") is not None:
            is_active = bool(data["active"])
        else:
            is_active = True

        domain = HandymanDomain(
            id=uuid4(),
            provider_id=provider_id,
            first_name=data.get("first_name"),
            last_name=data.get("last_name"),
            user_name=data.get("user_name"),
            email=email,
            phone_number=phone,
            profile_image=data.get("profile_image"),
            active=is_active,
            is_active=is_active,
            address=data.get("address"),
            category_id=data.get("category_id"),
            sub_category_id=data.get("sub_category_id"),
            country_code=data.get("country_code"),
            slug=data.get("slug"),
            created_at=datetime.now(timezone.utc),
        )
        return await self.handyman_repo.create_handyman(domain)

    async def update_handyman(
        self,
        provider_id: UUID,
        handyman_id: UUID,
        patch: dict[str, Any],
    ) -> HandymanDomain:
        existing = await self.handyman_repo.get_owned_by_id(handyman_id, provider_id)
        if not existing:
            raise HandymanNotFoundError(handyman_id)

        cleaned = {k: v for k, v in patch.items() if v is not None}
        if not cleaned:
            raise HandymanValidationError("No valid handyman fields provided for update.")

        if "phone_number" in cleaned:
            phone = normalize_ethiopian_phone(cleaned["phone_number"])
            if await self.handyman_repo.exists_by_phone_for_provider(
                provider_id, phone, exclude_id=handyman_id
            ):
                raise HandymanConflictError(
                    f"A handyman with phone number '{phone}' already exists for this provider.",
                    reason="handyman_phone_conflict",
                )
            cleaned["phone_number"] = phone

        if "email" in cleaned:
            cleaned["email"] = str(cleaned["email"]).lower().strip()

        if "is_active" in cleaned or "active" in cleaned:
            resolved_active = bool(
                cleaned["is_active"] if "is_active" in cleaned else cleaned["active"]
            )
            cleaned["active"] = resolved_active
            cleaned["is_active"] = resolved_active

        updated = await self.handyman_repo.update_handyman(handyman_id, provider_id, cleaned)
        if not updated:
            raise HandymanNotFoundError(handyman_id)
        return updated

    async def delete_handyman(self, provider_id: UUID, handyman_id: UUID) -> None:
        existing = await self.handyman_repo.get_owned_by_id(handyman_id, provider_id)
        if not existing:
            raise HandymanNotFoundError(handyman_id)

        if await self.handyman_repo.has_assigned_bookings(handyman_id):
            raise HandymanConflictError(
                "Handyman is assigned to existing bookings; deactivate instead.",
                reason="handyman_has_bookings",
            )

        deleted = await self.handyman_repo.delete_handyman(handyman_id, provider_id)
        if not deleted:
            raise HandymanNotFoundError(handyman_id)
