"""Domain models for Catalog, Services, Categories, and Subcategories."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ServiceType(StrEnum):
    FIXED = "fixed"
    FLEXIBLE = "flexible"


class PricingType(StrEnum):
    ONE_TIME = "ONE_TIME"
    RECURRING = "RECURRING"


class ServiceLocationMode(StrEnum):
    ONSITE = "onsite"
    REMOTE = "remote"
    HYBRID = "hybrid"


@dataclass
class CategoryDomain:
    id: UUID
    category_name: str
    image: str | None = None
    active: bool | None = True
    description: str | None = None


@dataclass
class SubCategoryDomain:
    id: UUID
    sub_category_name: str
    category_id: UUID
    category_name: str | None = None
    is_free: bool = False
    document_ids: list[UUID] = field(default_factory=list)


@dataclass
class ServiceDomain:
    id: UUID
    provider_id: UUID | None = None
    service_name: str = ""
    category_id: UUID | None = None
    sub_category_id: UUID | None = None
    price: float = 0.0
    type: str = ServiceType.FIXED
    pricing_type: str = PricingType.ONE_TIME
    service_location_mode: str = ServiceLocationMode.ONSITE
    description: str | None = None
    address: str | None = None
    category_name: str | None = None
    sub_category_name: str | None = None
    discount: float | None = None
    pre_payment: bool = False
    pre_payment_percent: float | None = None
    feature: bool = False
    status: bool = True
    active: bool = True
    slug: str | None = None
    service_image: list[dict | str] = field(default_factory=list)
    video: str | None = None
    duration: str | None = None
    is_archived: bool = False
    approved: bool = False
    allows_custom_offer: bool = False
    billing_interval: str | None = None
    billing_interval_count: int | None = None
    feature_requested_status: str | None = "none"
    feature_requested_at: datetime | None = None
    provider_name: str | None = None
    provider_email: str | None = None
    liked_user: list[str] = field(default_factory=list)
    review_count: int = 0
    review_sum: float = 0.0
    location: dict | None = None
    created_at: datetime | None = None

