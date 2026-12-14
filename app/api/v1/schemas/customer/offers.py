"""Customer custom service offer schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import ConfigDict, Field, field_validator

from app.api.v1.schemas.base import MobileApiSchema
from app.api.v1.schemas.offer import ServiceOfferOut


class CustomerOfferCreate(MobileApiSchema):
    """Input payload for a customer creating a custom-price service offer."""

    model_config = ConfigDict(extra="forbid")

    service_id: str = Field(alias="serviceId")
    provider_id: str = Field(alias="providerId")
    offered_price: float = Field(alias="offeredPrice", gt=0)
    message: str | None = None
    booking_date: datetime | str | None = Field(default=None, alias="bookingDate")
    booking_address: dict[str, Any] = Field(alias="bookingAddress")
    service_description: str = Field(alias="serviceDescription")
    expires_at: datetime | str | None = Field(default=None, alias="expiresAt")

    @field_validator("service_description")
    @classmethod
    def _validate_service_description(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("serviceDescription must not be empty.")
        return cleaned

    @field_validator("booking_address")
    @classmethod
    def _validate_booking_address(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not value:
            raise ValueError("bookingAddress must not be empty.")
        return value


__all__ = [
    "CustomerOfferCreate",
    "ServiceOfferOut",
]
