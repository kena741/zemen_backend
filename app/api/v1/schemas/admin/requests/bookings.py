"""Request schemas for Admin Bookings management."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.schemas.enums import BookingStatus


class CreateBookingRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    provider_id: UUID = Field(alias="providerId")
    service_id: UUID = Field(alias="serviceId")
    customer_id: UUID = Field(alias="customerId")
    booking_date: datetime = Field(alias="bookingDate")
    quantity: int = 1
    description: str | None = None
    payment_path: Literal["pay_now", "pay_later", "wallet", "mark_paid"] = Field(
        default="pay_later", alias="paymentPath"
    )
    booking_address: dict[str, Any] | None = Field(default=None, alias="bookingAddress")
    coupon_id: int | None = Field(default=None, alias="couponId")
    coupon_code: str | None = Field(default=None, alias="couponCode")
    unit_price: float | None = Field(default=None, alias="unitPrice")


class UpdateBookingStatusRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    status: BookingStatus
    apply_commission: bool = Field(default=True, alias="applyCommission")
    commission_percent: float | None = Field(default=10.0, alias="commissionPercent")
    commission_amount: float | None = Field(default=None, alias="commissionAmount")
    notify_provider: bool = Field(default=True, alias="notifyProvider")
    notify_customer: bool = Field(default=True, alias="notifyCustomer")


class UpdateBookingNoteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    admin_note: str | None = Field(default=None, alias="adminNote")


class PatchBookingOpsRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    clearance_meta: dict[str, Any] | None = Field(default=None, alias="clearanceMeta")
    admin_commission: float | None = Field(default=None, alias="adminCommission")
    admin_note: str | None = Field(default=None, alias="admin_note")
    provider_id: UUID | None = None
    customer_id: UUID | None = None
    handyman_id: UUID | None = None
    provider_myself: bool | None = Field(default=None, alias="providerMySelf")


class CycleReminderSendRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    kind: Literal["payment_due", "cycle_end"] = "cycle_end"
    channel: Literal["sms", "push", "both"] = "both"
    offset_days: int | None = Field(default=None, alias="offsetDays")
    due_at: str | None = Field(default=None, alias="dueAt")
    amount: float | None = None
    label: str | None = None
    audience: Literal["customer", "provider", "both"] = "both"


class BookingDocumentUpsertRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    doc_type: str = Field(alias="docType")
    storage_url: str = Field(alias="storageUrl")
    file_name: str | None = Field(default=None, alias="fileName")


class InitiateBookingPaymentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    booking_id: UUID | None = Field(default=None, alias="bookingId")
    phone_number: str | None = Field(default=None, alias="phoneNumber")


class VerifyBookingPaymentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    booking_id: UUID = Field(alias="bookingId")


class BookingPaymentWebhookRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    event: str | None = None
    tx_ref: str | None = None
    status: str | None = None
    reference: str | None = None


class RecollectBookingPaymentRequest(BaseModel):
    mode: Literal["wallet", "mark_paid"]


class SettleBookingPaymentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_total: float = Field(alias="jobTotal")
    platform_collected: float = Field(alias="platformCollected")
    cash_to_provider: float | None = Field(default=None, alias="cashToProvider")
    commission_percent: float | None = Field(default=None, alias="commissionPercent")
    commission_amount: float | None = Field(default=None, alias="commissionAmount")
    complete_job: bool = Field(default=False, alias="completeJob")
    replace_existing_payout: bool = Field(default=False, alias="replaceExistingPayout")
