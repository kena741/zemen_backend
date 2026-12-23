"""Customer custom job request schemas."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from decimal import Decimal, InvalidOperation

from pydantic import ConfigDict, Field, field_validator

from app.api.v1.schemas.base import MobileApiSchema
from app.api.v1.schemas.enums import FeatureRequestStatus
from app.api.v1.schemas.job import JobRequestOut


class CustomerJobCreate(MobileApiSchema):
    """Input payload for a customer creating a custom job request."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    description: str | None = None
    price: str | None = None
    status: FeatureRequestStatus | None = "accepted"
    handyman_id: str | None = Field(default=None, alias="handymanId")
    service_id: UUID | None = Field(default=None, alias="serviceId")
    service_model_list: list[Any] = Field(default_factory=list, alias="serviceModelList")
    bid_price: str | None = Field(default="0", alias="bidPrice")


class CustomerJobPatch(MobileApiSchema):
    """Allowlisted fields for updating a customer's job request."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    description: str | None = None
    price: str | None = None


class CustomerJobAcceptBid(MobileApiSchema):
    """Accept a provider bid on a customer-owned job request."""

    model_config = ConfigDict(extra="forbid")

    provider_id: UUID = Field(alias="providerId")
    bid_price: str = Field(alias="bidPrice")

    @field_validator("bid_price")
    @classmethod
    def _validate_bid_price(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Bid price must not be empty.")
        try:
            parsed = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError("Bid price must be a valid number.") from exc
        if not parsed.is_finite() or parsed <= 0:
            raise ValueError("Bid price must be greater than zero.")
        return cleaned


__all__ = [
    "CustomerJobAcceptBid",
    "CustomerJobCreate",
    "CustomerJobPatch",
    "JobRequestOut",
]
