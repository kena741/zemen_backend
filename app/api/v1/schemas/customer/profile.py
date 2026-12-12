"""Customer profile request and response schemas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator

from app.api.v1.schemas.base import MobileApiSchema
from app.core.utils.phone import normalize_ethiopian_phone


class CustomerOut(MobileApiSchema):
    id: UUID
    user_id: UUID | None = None
    first_name: str
    last_name: str
    phone: str
    email: str | None = None
    country_code: str | None = None
    user_name: str | None = None
    profile_pic: str | None = None
    fcm_token: str | None = Field(default=None, serialization_alias="fcmToken")
    login_type: str | None = "app"
    wallet_amount: Decimal | float | None = 0.0
    active: bool | None = True
    slug: str | None = None
    address: Any | None = None
    default_address: Any | None = None
    customer_addresses: Any | None = None
    created_at: datetime | None = None


class CustomerPatch(MobileApiSchema):
    """Allowlisted profile fields for update."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = None
    last_name: str | None = None
    user_name: str | None = None
    email: str | None = None
    country_code: str | None = None
    phone: str | None = None
    profile_pic: str | None = None
    fcm_token: str | None = Field(default=None, alias="fcmToken")
    customer_addresses: Any | None = None
    default_address: Any | None = None
    address: Any | None = None
    slug: str | None = None

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Phone number must not be empty.")
        return normalize_ethiopian_phone(cleaned)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Email must not be empty.")
        return cleaned

    @field_validator("fcm_token")
    @classmethod
    def _validate_fcm_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("FCM token must not be empty.")
        return cleaned
