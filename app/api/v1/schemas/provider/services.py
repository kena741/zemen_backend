"""Provider service management API schemas."""

from decimal import Decimal
from uuid import UUID

from pydantic import ConfigDict, Field

from app.api.v1.schemas.catalog import ServiceImageItem, ServiceLocation, ServiceOut
from app.api.v1.schemas.common import APIModel
from app.domain.catalog import PricingType, ServiceLocationMode, ServiceType


class ServiceCreate(APIModel):
    model_config = ConfigDict(extra="forbid")

    service_name: str = Field(alias="serviceName")
    description: str | None = None
    address: str | None = None
    category_id: UUID = Field(alias="categoryId")
    sub_category_id: UUID = Field(alias="subCategoryId")
    type: ServiceType = ServiceType.FIXED
    service_location_mode: ServiceLocationMode = Field(
        default=ServiceLocationMode.ONSITE, alias="serviceLocationMode"
    )
    price: Decimal
    discount: Decimal | None = Field(default=None, ge=0)
    pre_payment: bool = Field(default=False, alias="prePayment")
    status: bool = True
    active: bool | None = True
    slug: str | None = None
    service_image: list[ServiceImageItem] = Field(default_factory=list, alias="serviceImage")
    location: ServiceLocation | None = None
    duration: str | None = None
    allows_custom_offer: bool = False
    pricing_type: PricingType = PricingType.ONE_TIME
    billing_interval: str | None = None
    billing_interval_count: int | None = None
    pre_payment_percent: Decimal | None = Field(default=None, alias="prePaymentPercent")


class ServicePatch(APIModel):
    model_config = ConfigDict(extra="forbid")

    service_name: str | None = Field(default=None, alias="serviceName")
    description: str | None = None
    address: str | None = None
    category_id: UUID | None = Field(default=None, alias="categoryId")
    sub_category_id: UUID | None = Field(default=None, alias="subCategoryId")
    type: ServiceType | None = None
    service_location_mode: ServiceLocationMode | None = Field(default=None, alias="serviceLocationMode")
    price: Decimal | None = None
    discount: Decimal | None = Field(default=None, ge=0)
    pre_payment: bool | None = Field(default=None, alias="prePayment")
    status: bool | None = None
    active: bool | None = None
    slug: str | None = None
    service_image: list[ServiceImageItem] | None = Field(default=None, alias="serviceImage")
    location: ServiceLocation | None = None
    duration: str | None = None
    allows_custom_offer: bool | None = None
    pricing_type: PricingType | None = None
    billing_interval: str | None = None
    billing_interval_count: int | None = None
    pre_payment_percent: Decimal | None = Field(default=None, alias="prePaymentPercent")
    is_archived: bool | None = Field(default=None, alias="isArchived")


class ServiceDeleteResult(APIModel):
    ok: bool
    message: str | None = None


__all__ = [
    "ServiceCreate",
    "ServiceDeleteResult",
    "ServiceImageItem",
    "ServiceLocation",
    "ServiceOut",
    "ServicePatch",
]
