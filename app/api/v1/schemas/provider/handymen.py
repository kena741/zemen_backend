"""Provider handyman request and response schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import field_validator

from app.api.v1.schemas.base import MobileApiSchema
from app.core.utils.phone import normalize_ethiopian_phone


class HandymanOut(MobileApiSchema):
    id: UUID
    provider_id: UUID | None = None
    user_id: UUID | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone_number: str | None = None
    user_name: str | None = None
    profile_image: str | None = None
    active: bool | None = None
    is_active: bool | None = None
    address: str | None = None
    category_id: UUID | None = None
    sub_category_id: UUID | None = None
    country_code: str | None = None
    slug: str | None = None
    fcm_token: str | None = None
    created_at: datetime | None = None


class _HandymanWriteBase(MobileApiSchema):
    """Shared input normalization and validation for handyman create/patch payloads."""

    first_name: str | None = None
    last_name: str | None = None
    user_name: str | None = None
    email: str | None = None
    phone_number: str | None = None
    profile_image: str | None = None
    address: str | None = None
    category_id: UUID | None = None
    sub_category_id: UUID | None = None
    country_code: str | None = None
    slug: str | None = None

    @field_validator(
        "first_name",
        "last_name",
        "user_name",
        "profile_image",
        "address",
        "country_code",
        "slug",
        mode="before",
    )
    @classmethod
    def _strip_empty_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or None
        return value

    @field_validator("phone_number")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Phone number must not be empty.")
        return normalize_ethiopian_phone(cleaned)


class HandymanCreate(_HandymanWriteBase):
    active: bool | None = True
    is_active: bool | None = True


class HandymanPatch(_HandymanWriteBase):
    active: bool | None = None
    is_active: bool | None = None
