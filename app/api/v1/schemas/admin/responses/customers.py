"""Response schemas for Admin Customers management."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.schemas.admin.responses.providers import ProviderPushDispatchResult


class CustomerItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    user_id: UUID | None = Field(default=None, serialization_alias="userId")
    first_name: str | None = Field(default=None, serialization_alias="firstName")
    last_name: str | None = Field(default=None, serialization_alias="lastName")
    phone: str | None = None
    email: str | None = None
    country_code: str | None = Field(default="+251", serialization_alias="countryCode")
    user_name: str | None = Field(default=None, serialization_alias="userName")
    profile_pic: str | None = Field(default=None, serialization_alias="profilePic")
    fcm_token: str | None = Field(default=None, serialization_alias="fcmToken")
    wallet_amount: float = Field(default=0.0, serialization_alias="walletAmount")
    active: bool | None = True
    slug: str | None = None
    address: Any | None = None
    default_address: Any | None = Field(default=None, serialization_alias="defaultAddress")
    customer_addresses: Any | None = Field(default=None, serialization_alias="customerAddresses")
    signup_source: str | None = Field(default=None, serialization_alias="signupSource")
    admin_note: str | None = Field(default=None, serialization_alias="adminNote")
    created_at: datetime | None = Field(default=None, serialization_alias="createdAt")
    updated_at: datetime | None = Field(default=None, serialization_alias="updatedAt")
    archived_at: datetime | None = Field(default=None, serialization_alias="archivedAt")


class CustomerStatsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    completed_bookings: int = Field(serialization_alias="completedBookings")
    active_bookings: int = Field(serialization_alias="activeBookings")
    total_spend: float = Field(serialization_alias="totalSpend")
    last_booking_date: datetime | None = Field(default=None, serialization_alias="lastBookingDate")


class CustomerDetailResponse(BaseModel):
    data: CustomerItemResponse
    stats: CustomerStatsResponse


class CustomerListResponse(BaseModel):
    data: list[CustomerItemResponse]


class CustomerSmsResult(BaseModel):
    sent: bool
    recipient: str | None = None
    error: str | None = None


class CustomerCreateResponse(BaseModel):
    data: CustomerItemResponse
    temporary_password: str = Field(serialization_alias="temporaryPassword")
    sms: CustomerSmsResult


class CustomerJobRequestItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    created_at: datetime = Field(serialization_alias="createdAt")
    title: str | None = None
    description: str | None = None
    price: str | None = None
    status: str | None = None
    accepted: bool | None = None
    is_paid: bool | None = Field(default=None, serialization_alias="isPaid")


class CustomerJobRequestListResponse(BaseModel):
    data: list[CustomerJobRequestItemResponse]


class CustomerVerifyDocumentItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    customer_id: UUID = Field(serialization_alias="customerId")
    customer_name: str | None = Field(default=None, serialization_alias="customerName")
    customer_email: str | None = Field(default=None, serialization_alias="customerEmail")
    document_id: UUID | None = Field(default=None, serialization_alias="documentId")
    document_image: str | None = Field(default=None, serialization_alias="documentImage")
    is_verify: bool | None = Field(default=None, serialization_alias="isVerify")
    rejection_reason: str | None = Field(default=None, serialization_alias="rejectionReason")
    document_name: str | None = Field(default=None, serialization_alias="documentName")
    created_at: datetime | None = Field(default=None, serialization_alias="createdAt")
    updated_at: datetime | None = Field(default=None, serialization_alias="updatedAt")


class CustomerVerifyDocumentListResponse(BaseModel):
    data: list[CustomerVerifyDocumentItemResponse]


class CustomerVerifyDocumentSingleResponse(BaseModel):
    data: CustomerVerifyDocumentItemResponse


class CustomerDocumentRequestItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    customer_id: UUID = Field(serialization_alias="customerId")
    document_id: UUID = Field(serialization_alias="documentId")
    requested_by: UUID | None = Field(default=None, serialization_alias="requestedBy")
    note: str | None = None
    status: str
    verify_document_id: UUID | None = Field(default=None, serialization_alias="verifyDocumentId")
    created_at: datetime | None = Field(default=None, serialization_alias="createdAt")
    updated_at: datetime | None = Field(default=None, serialization_alias="updatedAt")
    document_name: str | None = Field(default=None, serialization_alias="documentName")
    document_description: str | None = Field(default=None, serialization_alias="documentDescription")


class CustomerDocumentRequestListResponse(BaseModel):
    requests: list[CustomerDocumentRequestItemResponse]


class CustomerDocumentRequestSendResponse(BaseModel):
    request: CustomerDocumentRequestItemResponse
    push: ProviderPushDispatchResult

