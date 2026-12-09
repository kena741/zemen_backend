"""Request schemas for Admin Customers management."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class CreateCustomerRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    first_name: str = Field(alias="firstName")
    last_name: str = Field(alias="lastName")
    phone: str
    email: EmailStr | None = None
    country_code: str | None = Field(default="+251", alias="countryCode")
    password: str | None = None


class UpdateCustomerNoteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    admin_note: str | None = Field(default=None, alias="adminNote")


class ArchiveCustomerRequest(BaseModel):
    action: Literal["archive", "restore"]


class SendCustomerPushRequest(BaseModel):
    title: str
    body: str
    route: str | None = None


class BulkLeadItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    first_name: str | None = Field(default=None, alias="firstName")
    last_name: str | None = Field(default=None, alias="lastName")
    phone: str | None = None
    signup_source: str | None = Field(default=None, alias="signupSource")
    address: str | dict | None = None
    admin_note: str | None = Field(default=None, alias="adminNote")


class BulkLeadsRequest(BaseModel):
    leads: list[BulkLeadItem]


class RegisterCustomerRequest(BaseModel):
    password: str | None = None


class UpdateCustomerBookingRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    booking_id: UUID
    admin_note: str | None = None
    admin_commission: float | None = Field(default=None, alias="adminCommission")
    clearance_meta: dict[str, Any] | None = Field(default=None, alias="clearanceMeta")
    provider_id: UUID | None = None
    customer_id: UUID | None = None
    handyman_id: UUID | None = None
    provider_myself: bool | None = Field(default=None, alias="providerMySelf")

