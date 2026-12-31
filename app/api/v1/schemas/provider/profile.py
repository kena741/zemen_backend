"""Provider profile request and response schemas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import field_validator

from app.api.v1.schemas.base import MobileApiSchema
from app.core.utils.phone import normalize_ethiopian_phone


class ProviderOut(MobileApiSchema):
    id: UUID
    user_id: UUID
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    user_name: str | None = None
    phone_number: str | None = None
    profile_image: str | None = None
    banner: str | None = None
    address: str | None = None
    country: str | None = None
    country_code: str | None = None
    currency: str | None = None
    slug: str | None = None
    active: bool
    wallet_amount: Decimal | None = None
    activation_paid: bool
    provider_type: str | None = None
    company_verification_status: str | None = None
    service_tier_max: int
    service_tier_tx_ref: str | None = None
    profession_id: str | None = None
    category_id: str | None = None
    company_license_url: str | None = None
    company_rejection_reason: str | None = None
    location: Any | None = None
    created_at: datetime | None = None


class ProviderPatch(MobileApiSchema):
    first_name: str | None = None
    last_name: str | None = None
    user_name: str | None = None
    phone_number: str | None = None
    email: str | None = None
    profile_image: str | None = None
    banner: str | None = None
    address: str | None = None
    country: str | None = None
    country_code: str | None = None
    currency: str | None = None
    location: Any | None = None
    social_links: Any | None = None
    fcm_token: str | None = None
    slug: str | None = None

    @field_validator("phone_number")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Phone number must not be empty.")
        return normalize_ethiopian_phone(cleaned)

    @field_validator("fcm_token")
    @classmethod
    def _validate_fcm_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("FCM token must not be empty.")
        return cleaned
