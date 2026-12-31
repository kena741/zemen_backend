"""Unit tests for provider service schemas and ProviderServiceManagementService."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.api.v1.schemas.catalog import ServiceImageItem, ServiceLocation
from app.api.v1.schemas.provider.services import ServiceCreate, ServicePatch
from app.core.services.provider.provider_services_service import ProviderServiceManagementService
from app.domain.catalog import PricingType, ServiceDomain, ServiceLocationMode, ServiceType
from app.domain.exceptions import EntityNotFoundError, ValidationError


# ============================================================
#  Schema Validation Unit Tests
# ============================================================


class TestServiceSchemas:
    def test_service_create_defaults_and_aliases(self):
        cid, scid = uuid4(), uuid4()
        payload = ServiceCreate(
            serviceName="Plumbing Repair",
            categoryId=cid,
            subCategoryId=scid,
            price=Decimal("250.00"),
        )
        assert payload.service_name == "Plumbing Repair"
        assert payload.type == ServiceType.FIXED
        assert payload.pricing_type == PricingType.ONE_TIME
        assert payload.service_location_mode == ServiceLocationMode.ONSITE
        assert payload.discount is None

    def test_service_create_forbids_admin_or_unknown_fields(self):
        base = {
            "serviceName": "Plumbing",
            "categoryId": str(uuid4()),
            "subCategoryId": str(uuid4()),
            "price": 100,
        }
        for forbidden in [{"approved": True}, {"feature": True}, {"unknownField": "x"}]:
            with pytest.raises(PydanticValidationError):
                ServiceCreate.model_validate({**base, **forbidden})

    def test_service_patch_forbids_admin_or_unknown_fields(self):
        for forbidden in [{"approved": True}, {"feature": True}, {"extraKey": 1}]:
            with pytest.raises(PydanticValidationError):
                ServicePatch.model_validate(forbidden)

    def test_service_enums_enforced(self):
        base = {
            "serviceName": "Cleaning",
            "categoryId": str(uuid4()),
            "subCategoryId": str(uuid4()),
            "price": 100,
        }
        with pytest.raises(PydanticValidationError):
            ServiceCreate.model_validate({**base, "type": "hourly"})
        with pytest.raises(PydanticValidationError):
            ServiceCreate.model_validate({**base, "pricing_type": "MONTHLY"})
        with pytest.raises(PydanticValidationError):
            ServiceCreate.model_validate({**base, "serviceLocationMode": "on_site"})

        valid = ServiceCreate.model_validate(
            {
                **base,
                "type": "flexible",
                "pricing_type": "RECURRING",
                "serviceLocationMode": "hybrid",
                "discount": "15.50",
            }
        )
        assert valid.type == ServiceType.FLEXIBLE
        assert valid.pricing_type == PricingType.RECURRING
        assert valid.service_location_mode == ServiceLocationMode.HYBRID
        assert valid.discount == Decimal("15.50")

    def test_service_image_item_coerces_str_and_validates_dict(self):
        from_str = ServiceImageItem.model_validate("https://example.com/a.jpg")
        assert from_str.url == "https://example.com/a.jpg"
        assert from_str.sort_order == 0
        assert from_str.is_primary is False

        from_dict = ServiceImageItem.model_validate(
            {"url": "https://example.com/b.jpg", "sort_order": 1, "is_primary": True}
        )
        assert from_dict.is_primary is True

        with pytest.raises(PydanticValidationError):
            ServiceImageItem.model_validate({"url": ""})
        with pytest.raises(PydanticValidationError):
            ServiceImageItem.model_validate({"url": "https://example.com/c.jpg", "extra": 1})

    def test_service_location_aggregates_and_validates_both_shapes(self):
        loc_only = ServiceLocation.model_validate({"latitude": 9.018507, "longitude": 38.7988042})
        assert loc_only.geopoint is not None
        assert loc_only.geopoint.latitude == 9.018507

        pos_only = ServiceLocation.model_validate(
            {
                "geohash": "scee7x74ktkw",
                "geopoint": {"latitude": 9.04903, "longitude": 38.8300029},
            }
        )
        assert pos_only.latitude == 9.04903
        assert pos_only.longitude == 38.8300029
        assert pos_only.geohash == "scee7x74ktkw"

        with pytest.raises(PydanticValidationError):
            ServiceLocation.model_validate({"latitude": 9.0})  # missing longitude
        with pytest.raises(PydanticValidationError):
            ServiceLocation.model_validate({"latitude": 95.0, "longitude": 38.0})  # out of range
        with pytest.raises(PydanticValidationError):
            ServiceLocation.model_validate({"latitude": 9.0, "longitude": 38.0, "foo": "bar"})


# ============================================================
#  Service Layer Unit Tests (Mocked Repositories)
# ============================================================


def _make_service_domain(provider_id=None, service_id=None) -> ServiceDomain:
    return ServiceDomain(
        id=service_id or uuid4(),
        provider_id=provider_id or uuid4(),
        service_name="Test Service",
        category_id=uuid4(),
        sub_category_id=uuid4(),
        price=200.0,
        created_at=datetime.now(timezone.utc),
    )


class TestProviderServiceManagementService:
    @pytest.fixture
    def repos(self):
        service_repo = MagicMock()
        service_repo.list_services = AsyncMock()
        service_repo.get_by_id_enriched = AsyncMock()
        service_repo.count_active_by_provider = AsyncMock()
        service_repo.create_service = AsyncMock()
        service_repo.update_service_fields = AsyncMock()
        service_repo.delete_service = AsyncMock()
        service_repo.update_feature_request = AsyncMock()

        provider_repo = MagicMock()
        provider_repo.get_by_id = AsyncMock()
        return service_repo, provider_repo

    @pytest.mark.asyncio
    async def test_create_service_blocks_when_no_plan(self, repos):
        service_repo, provider_repo = repos
        provider_repo.get_by_id.return_value = MagicMock(service_tier_max=0)
        svc = ProviderServiceManagementService(service_repo, provider_repo)

        with pytest.raises(ValidationError, match="No active service plan found"):
            await svc.create_service(
                uuid4(),
                {
                    "service_name": "S1",
                    "category_id": uuid4(),
                    "sub_category_id": uuid4(),
                    "price": 100,
                },
            )
        service_repo.create_service.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_create_service_blocks_when_tier_quota_reached(self, repos):
        service_repo, provider_repo = repos
        provider_repo.get_by_id.return_value = MagicMock(service_tier_max=2)
        service_repo.count_active_by_provider.return_value = 2
        svc = ProviderServiceManagementService(service_repo, provider_repo)

        with pytest.raises(ValidationError, match="Tier limit reached"):
            await svc.create_service(
                uuid4(),
                {
                    "service_name": "S3",
                    "category_id": uuid4(),
                    "sub_category_id": uuid4(),
                    "price": 100,
                },
            )
        service_repo.create_service.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_create_service_passes_normalized_domain(self, repos):
        service_repo, provider_repo = repos
        pid = uuid4()
        provider_repo.get_by_id.return_value = MagicMock(service_tier_max=3)
        service_repo.count_active_by_provider.return_value = 1
        service_repo.create_service.side_effect = lambda d: d
        svc = ProviderServiceManagementService(service_repo, provider_repo)

        created = await svc.create_service(
            pid,
            {
                "service_name": "Deep Clean",
                "category_id": uuid4(),
                "sub_category_id": uuid4(),
                "price": Decimal("350"),
                "discount": Decimal("25"),
                "type": "flexible",
                "pricing_type": "RECURRING",
                "service_location_mode": "remote",
                "service_image": [{"url": "https://example.com/1.jpg", "sort_order": 0, "is_primary": True}],
                "location": {"latitude": 9.0, "longitude": 38.7},
            },
        )
        assert created.provider_id == pid
        assert created.discount == 25.0
        assert created.pricing_type == "RECURRING"
        assert created.service_location_mode == "remote"
        assert created.approved is False
        assert created.feature is False
        service_repo.create_service.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_service_enforces_ownership(self, repos):
        service_repo, provider_repo = repos
        owner_id, other_id, sid = uuid4(), uuid4(), uuid4()
        service_repo.get_by_id_enriched.return_value = _make_service_domain(owner_id, sid)
        svc = ProviderServiceManagementService(service_repo, provider_repo)

        found = await svc.get_service(owner_id, sid)
        assert found.id == sid

        with pytest.raises(EntityNotFoundError):
            await svc.get_service(other_id, sid)

    @pytest.mark.asyncio
    async def test_update_service_converts_decimals_and_raises_on_missing(self, repos):
        service_repo, provider_repo = repos
        pid, sid = uuid4(), uuid4()
        service_repo.update_service_fields.return_value = _make_service_domain(pid, sid)
        svc = ProviderServiceManagementService(service_repo, provider_repo)

        await svc.update_service(pid, sid, {"price": 400, "discount": 10.5})
        call_kwargs = service_repo.update_service_fields.call_args.kwargs
        assert call_kwargs["patch"]["price"] == Decimal("400")
        assert call_kwargs["patch"]["discount"] == Decimal("10.5")

        service_repo.update_service_fields.return_value = None
        with pytest.raises(EntityNotFoundError):
            await svc.update_service(pid, sid, {"service_name": "Updated"})

    @pytest.mark.asyncio
    async def test_delete_service_raises_when_not_found(self, repos):
        service_repo, provider_repo = repos
        service_repo.delete_service.return_value = False
        svc = ProviderServiceManagementService(service_repo, provider_repo)

        with pytest.raises(EntityNotFoundError):
            await svc.delete_service(uuid4(), uuid4())
