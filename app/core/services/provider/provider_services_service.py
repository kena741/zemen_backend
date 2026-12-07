"""Provider-owned service management, tier limit checks, and CRUD."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.domain.catalog import ServiceDomain
from app.domain.exceptions import EntityNotFoundError, ValidationError
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_repo import ServiceRepository


class ProviderServiceManagementService:
    def __init__(
        self,
        service_repo: ServiceRepository,
        provider_repo: ProviderRepository,
    ) -> None:
        self.service_repo = service_repo
        self.provider_repo = provider_repo

    async def list_provider_services(
        self,
        provider_id: UUID,
        include_archived: bool = False,
    ) -> list[ServiceDomain]:
        return await self.service_repo.list_services(
            include_archived=include_archived,
            provider_id=provider_id,
        )

    async def get_service(self, provider_id: UUID, service_id: UUID) -> ServiceDomain:
        service = await self.service_repo.get_by_id_enriched(service_id)
        if not service or service.provider_id != provider_id:
            raise EntityNotFoundError("Service", service_id)
        return service

    async def create_service(self, provider_id: UUID, data: dict[str, Any]) -> ServiceDomain:
        provider = await self.provider_repo.get_by_id(provider_id)
        tier_max = provider.service_tier_max if provider else 0
        if tier_max <= 0:
            raise ValidationError(
                "No active service plan found. Please purchase a service plan to create services."
            )

        active_count = await self.service_repo.count_active_by_provider(provider_id)
        if active_count >= tier_max:
            raise ValidationError(
                f"Tier limit reached ({active_count}/{tier_max} services). Please upgrade your tier."
            )

        now = datetime.now(timezone.utc)
        domain = ServiceDomain(
            id=uuid4(),
            provider_id=provider_id,
            service_name=data["service_name"],
            description=data.get("description"),
            address=data.get("address"),
            category_id=data["category_id"],
            category_name=data.get("category_name"),
            sub_category_id=data["sub_category_id"],
            sub_category_name=data.get("sub_category_name"),
            type=str(data.get("type", "fixed")),
            pricing_type=str(data.get("pricing_type", "ONE_TIME")),
            service_location_mode=str(data.get("service_location_mode", "onsite")),
            price=float(data["price"]),
            discount=float(data["discount"]) if data.get("discount") is not None else None,
            pre_payment=bool(data.get("pre_payment", False)),
            pre_payment_percent=(
                float(data["pre_payment_percent"])
                if data.get("pre_payment_percent") is not None
                else None
            ),
            feature=False,
            status=bool(data.get("status", True)),
            active=bool(data.get("active", True)),
            slug=data.get("slug"),
            service_image=list(data.get("service_image") or []),
            location=data.get("location"),
            video=data.get("video"),
            duration=data.get("duration"),
            is_archived=False,
            approved=False,
            allows_custom_offer=bool(data.get("allows_custom_offer", False)),
            billing_interval=data.get("billing_interval"),
            billing_interval_count=data.get("billing_interval_count"),
            feature_requested_status="none",
            created_at=now,
        )
        return await self.service_repo.create_service(domain)

    async def update_service(
        self,
        provider_id: UUID,
        service_id: UUID,
        patch: dict[str, Any],
    ) -> ServiceDomain:
        clean_patch = dict(patch)
        if "price" in clean_patch and clean_patch["price"] is not None:
            clean_patch["price"] = Decimal(str(clean_patch["price"]))
        if "discount" in clean_patch and clean_patch["discount"] is not None:
            clean_patch["discount"] = Decimal(str(clean_patch["discount"]))
        updated = await self.service_repo.update_service_fields(
            service_id=service_id,
            provider_id=provider_id,
            patch=clean_patch,
        )
        if not updated:
            raise EntityNotFoundError("Service", service_id)
        return updated

    async def delete_service(self, provider_id: UUID, service_id: UUID) -> bool:
        deleted = await self.service_repo.delete_service(service_id, provider_id)
        if not deleted:
            raise EntityNotFoundError("Service", service_id)
        return True

    async def request_featured(self, provider_id: UUID, service_id: UUID) -> ServiceDomain:
        service = await self.get_service(provider_id, service_id)
        await self.service_repo.update_feature_request(
            service_id=service_id,
            feature=False,
            feature_status="pending",
        )
        updated = await self.service_repo.get_by_id_enriched(service_id)
        return updated or service

    async def count_active_services(self, provider_id: UUID) -> int:
        return await self.service_repo.count_active_by_provider(provider_id)
