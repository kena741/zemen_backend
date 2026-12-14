"""Customer custom job request schemas."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import ConfigDict, Field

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


__all__ = [
    "CustomerJobCreate",
    "CustomerJobPatch",
    "JobRequestOut",
]
