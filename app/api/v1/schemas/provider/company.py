"""Provider company request and response schemas."""

from __future__ import annotations

from uuid import UUID

from pydantic import field_validator

from app.api.v1.schemas.base import MobileApiSchema


class CompanyOut(MobileApiSchema):
    id: UUID
    provider_id: UUID
    name: str
    website: str | None = None
    company_name: str | None = None
    industry: str | None = None
    company_size: str | None = None
    headquarters: str | None = None
    founded: str | None = None
    profile_bio: str | None = None
    banner_image: str | None = None


class CompanyWrite(MobileApiSchema):
    name: str | None = None
    website: str | None = None
    company_name: str | None = None
    industry: str | None = None
    company_size: str | None = None
    headquarters: str | None = None
    founded: str | None = None
    profile_bio: str | None = None
    banner_image: str | None = None

    @field_validator(
        "name",
        "website",
        "company_name",
        "industry",
        "company_size",
        "headquarters",
        "founded",
        "profile_bio",
        "banner_image",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value
