"""Shared Pydantic schemas for Custom Service Offers."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator

from app.api.v1.schemas.base import MobileApiSchema


class ServiceOfferOut(MobileApiSchema):
    id: UUID
    service_id: str = Field(serialization_alias="serviceId")
    customer_id: str = Field(serialization_alias="customerId")
    provider_id: str = Field(serialization_alias="providerId")
    offered_price: float = Field(serialization_alias="offeredPrice")
    status: str
    message: str | None = None
    booking_id: str | None = Field(default=None, serialization_alias="bookingId")
    expires_at: datetime | None = Field(default=None, serialization_alias="expiresAt")
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    booking_date: datetime | None = Field(default=None, serialization_alias="bookingDate")
    booking_address: dict[str, Any] | None = Field(default=None, serialization_alias="bookingAddress")
    service_description: str | None = Field(default=None, serialization_alias="serviceDescription")
    service_name: str | None = Field(default=None, serialization_alias="serviceName")
    customer_name: str | None = Field(default=None, serialization_alias="customerName")
    provider_name: str | None = Field(default=None, serialization_alias="providerName")


class AttachOfferBookingBody(MobileApiSchema):
    model_config = ConfigDict(extra="forbid")

    booking_id: str = Field(alias="bookingId")

    @field_validator("booking_id")
    @classmethod
    def _validate_booking_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("bookingId must not be empty.")
        return str(UUID(cleaned))


AttachBookingBody = AttachOfferBookingBody

__all__ = [
    "AttachBookingBody",
    "AttachOfferBookingBody",
    "ServiceOfferOut",
]
