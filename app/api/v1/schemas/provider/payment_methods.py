"""Provider payout payment method request and response schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import field_validator

from app.api.v1.schemas.base import MobileApiSchema


class PaymentMethodOut(MobileApiSchema):
    id: UUID
    provider_id: UUID
    method_type: str
    method_code: str
    method_name: str
    holder_name: str | None = None
    account_number: str | None = None
    swift_code: str | None = None
    bank_name: str | None = None
    branch_city: str | None = None
    branch_country: str | None = None
    is_active: bool = True
    is_default: bool = False
    currency: str = "ETB"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class _PaymentMethodWriteBase(MobileApiSchema):
    """Shared input normalization and validation for payment method upsert/patch."""

    method_type: str | None = None
    method_code: str | None = None
    method_name: str | None = None
    holder_name: str | None = None
    account_number: str | None = None
    swift_code: str | None = None
    bank_name: str | None = None
    branch_city: str | None = None
    branch_country: str | None = None
    is_active: bool | None = None
    is_default: bool | None = None
    currency: str | None = None

    @field_validator(
        "method_name",
        "holder_name",
        "swift_code",
        "bank_name",
        "branch_city",
        "branch_country",
        mode="before",
    )
    @classmethod
    def _strip_empty_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("method_type", "method_code", mode="before")
    @classmethod
    def _normalize_lower_code(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or None
        return value

    @field_validator("currency", mode="before")
    @classmethod
    def _normalize_currency(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip().upper()
            return cleaned or None
        return value

    @field_validator("account_number")
    @classmethod
    def _validate_account_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("accountNumber must not be empty.")
        return cleaned


class PaymentMethodUpsert(_PaymentMethodWriteBase):
    account_number: str


class PaymentMethodPatch(_PaymentMethodWriteBase):
    pass


PaymentMethodWrite = PaymentMethodUpsert
