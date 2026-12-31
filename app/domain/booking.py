"""Domain models for Bookings, operational status transitions, and wallet ledgers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID


@dataclass
class BookingDetailDomain:
    id: UUID
    provider_id: UUID
    customer_id: UUID | None = None
    service_id: UUID | None = None
    service_name: str | None = None
    customer_name: str = "Customer"
    customer_phone: str = ""
    customer_email: str | None = None
    provider_name: str = "Provider"
    provider_phone: str | None = None
    provider_email: str | None = None
    price: float = 0.0
    total_amount: float = 0.0
    quantity: int = 1
    booking_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    payment_completed: bool = False
    payment_status: str = "pending_payment"
    payment_type: str | None = None
    status: str | None = "pending"
    description: str | None = None
    booking_address: dict[str, Any] | None = None
    admin_commission: float | None = None
    admin_note: str | None = None
    is_archived: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    # Admin booking detail fields
    sub_total: float | None = None
    discount: str | None = None
    service_image: str | None = None
    otp: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    reason: str | None = None
    provider_myself: bool = False
    extra_charge_amount: str | None = None
    extra_charge_model: dict[str, Any] | None = None
    coupon: str | None = None
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    next_cycle_due: bool = False
    archive_note: str | None = None
    service_proof: dict[str, Any] | None = None
    hold_time: list[Any] | None = None
    payment_id: str | None = None
    hire_stage: str | None = None
    testing_started_at: datetime | None = None
    testing_ends_at: datetime | None = None
    hire_cancelled_from: str | None = None
    needs_discussion: bool | None = None
    clearance_meta: dict[str, Any] | None = None
    clearance_suggestion: dict[str, Any] | None = None
    company_name: str | None = None
    from_ereft: bool = False
    customer_user_id: UUID | None = None
    provider_user_id: UUID | None = None


@dataclass
class BookingDocumentDomain:
    id: UUID
    booking_id: UUID
    doc_type: str
    storage_url: str
    file_name: str | None = None
    uploaded_at: datetime | None = None


@dataclass
class BookingTransitionResultDomain:
    ok: bool
    status: str
    unchanged: bool = False
    provider_payout: float | None = None
    provider_clawback: float | None = None
    customer_refund: float | None = None


@dataclass
class CommissionConfigDomain:
    default_commission_rate: float = 10.0
    min_commission_rate: float = 0.0
    max_commission_rate: float = 100.0


@dataclass
class BookingWalletLedgerItemDomain:
    id: UUID
    user_id: UUID | None = None
    amount: str | None = None
    is_credit: bool | None = None
    note: str | None = None
    type: str | None = None
    payment_type: str | None = None
    created_date: datetime | None = None


@dataclass
class BookingDomain:
    id: UUID
    provider_id: UUID
    first_name: str = ""
    last_name: str = ""
    phone_number: str = ""
    customer_id: UUID | None = None
    service_id: UUID | None = None
    handyman_id: UUID | None = None
    payment_id: UUID | None = None
    provider_user_id: UUID | None = None
    customer_user_id: UUID | None = None
    service_name: str | None = None
    email: str | None = None
    price: float | None = 0.0
    discount: str | None = None
    total_amount: float | None = 0.0
    sub_total: float | None = 0.0
    tax_list: list[Any] | dict[str, Any] = field(default_factory=list)
    quantity: int = 1
    booking_date: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    payment_completed: bool = False
    payment_status: str = "pending_payment"
    payment_type: str | None = None
    status: str | None = "pending"
    reason: str | None = None
    country_code: str | None = None
    is_archived: bool = False
    pre_payment_extra_charge_payment: bool = False
    post_job_payment: bool = False
    provider_myself: bool = False
    description: str | None = None
    service_image: str | None = None
    booking_address: dict[str, Any] | None = None
    service_details: dict[str, Any] | list[Any] | None = None
    service_proof: dict[str, Any] | None = None
    service_proof_updated_at: datetime | None = None
    otp: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    hold_time: list[Any] | None = None
    extra_charge_amount: str | None = None
    extra_charge_gst: bool | None = None
    extra_charge_model: dict[str, Any] | None = None
    post_job: bool | None = False
    coupon: str | None = None
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    next_cycle_due: bool = False
    next_cycle_notified_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    customer_name: str | None = None
    provider_name: str | None = None
    handyman_name: str | None = None


@dataclass
class MonthlyEarningsDomain:
    year: int
    month: int
    month_name: str
    total_earnings: float
    completed_bookings_count: int


# Allowed booking lifecycle transitions:
# pending -> accepted -> in_progress -> (hold optional) -> pending_approval / pending_extra_payment -> completed
# (with legacy on_going / on_the_way aliases and direct in_progress -> completed preserved)
_IN_PROGRESS_TARGETS: set[str] = {
    "hold",
    "pending_approval",
    "pending_extra_payment",
    "completed",
}

PROVIDER_BOOKING_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"accepted", "declined", "rejected"},
    "accepted": {"on_the_way", "on_going", "in_progress", "declined", "rejected"},
    "on_the_way": {"on_going", "in_progress", *_IN_PROGRESS_TARGETS},
    "on_going": set(_IN_PROGRESS_TARGETS),
    "in_progress": set(_IN_PROGRESS_TARGETS),
    "hold": {
        "on_the_way",
        "on_going",
        "in_progress",
        "pending_approval",
        "pending_extra_payment",
        "completed",
    },
    "pending_extra_payment": {
        "pending_approval",
        "completed",
        "in_progress",
        "on_going",
        "on_the_way",
    },
    "pending_approval": {"completed"},
}

CUSTOMER_BOOKING_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"cancelled"},
    "accepted": {"cancelled", "completed"},
    "on_going": {"completed"},
    "on_the_way": {"completed"},
    "in_progress": {"completed"},
    "hold": {"completed"},
    "pending_approval": {"completed"},
}


def build_booking_transition_updates(
    booking: BookingDomain,
    *,
    current_status: str,
    target_status: str,
    now: datetime,
    reason: str | None = None,
    mark_payment_completed: bool = True,
) -> dict[str, Any]:
    """Build field updates (start_time, hold_time, end_time, payment flags) for a status change."""
    updates: dict[str, Any] = {"status": target_status}
    if reason:
        updates["reason"] = reason

    if current_status == "hold" and target_status != "hold":
        hold_records = list(booking.hold_time or [])
        if hold_records:
            last_hold = dict(hold_records[-1])
            last_hold["resumed_at"] = now.isoformat()
            hold_records[-1] = last_hold
            updates["hold_time"] = hold_records

    if target_status in {"on_the_way", "on_going", "in_progress"}:
        if current_status == "accepted":
            updates["start_time"] = now
    elif target_status == "hold":
        hold_records = list(booking.hold_time or [])
        hold_records.append({"held_at": now.isoformat(), "reason": reason})
        updates["hold_time"] = hold_records
    elif target_status == "completed":
        updates["end_time"] = now
        if mark_payment_completed:
            updates["payment_status"] = "payment_completed"
            updates["payment_completed"] = True

    return updates
