"""Provider job discovery and bidding schemas."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from pydantic import ConfigDict, Field, field_validator

from app.api.v1.schemas.base import MobileApiSchema
from app.api.v1.schemas.job import JobRequestOut


class JobBidCreate(MobileApiSchema):
    """Input payload for a provider submitting or updating a bid on an open job."""

    model_config = ConfigDict(extra="forbid")

    bid_price: str = Field(alias="bidPrice")
    message: str | None = None
    note: str | None = None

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
    "JobBidCreate",
    "JobRequestOut",
]
