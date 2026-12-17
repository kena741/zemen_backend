"""Customer booking API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from app.api.v1.schemas.base import MobileApiSchema
from app.api.v1.schemas.booking import BookingOut
from app.api.v1.schemas.booking_actions import CancelBookingBody


class CustomerBookingCreate(MobileApiSchema):
    """Minimal tamper-proof payload accepted when a customer creates a booking."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )

    service_id: UUID
    booking_date: datetime
    booking_address: dict[str, Any] = Field(min_length=1)
    description: str | None = None
    quantity: int = Field(default=1, ge=1)
    coupon: str | None = None
    payment_type: str | None = None
    post_job: bool = False
    post_job_payment: bool = False

    @field_validator("coupon", "description", "payment_type", mode="before")
    @classmethod
    def _strip_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


class PayBookingWalletBody(MobileApiSchema):
    extra_payment: bool = Field(default=False, alias="extraPayment")
    remaining_balance: bool = Field(default=False, alias="remainingBalance")
    full_obligation: float | None = Field(default=None, alias="fullObligation")


__all__ = [
    "BookingOut",
    "CancelBookingBody",
    "CustomerBookingCreate",
    "PayBookingWalletBody",
]
