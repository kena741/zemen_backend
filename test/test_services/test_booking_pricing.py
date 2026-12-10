"""Unit tests for customer booking pricing, prepayment, and recurring period helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from app.core.services.customer.booking_pricing import (
    BookingPriceBreakdown,
    build_service_details_snapshot,
    compute_discounted_unit_price,
    compute_prepayment_due,
    compute_recurring_period,
)
from app.domain.catalog import ServiceDomain


def test_compute_discounted_unit_price():
    assert compute_discounted_unit_price(1000.0, 15.0) == (
        Decimal("1000.00"),
        Decimal("850.00"),
    )
    assert compute_discounted_unit_price(500.0, None) == (
        Decimal("500.00"),
        Decimal("500.00"),
    )


def test_compute_prepayment_due():
    assert compute_prepayment_due(Decimal("1000.00"), True, 30.0) == Decimal("300.00")
    assert compute_prepayment_due(Decimal("1000.00"), False, 30.0) == Decimal("1000.00")
    assert compute_prepayment_due(Decimal("1000.00"), True, None) == Decimal("1000.00")
    assert compute_prepayment_due(Decimal("1000.00"), True, 100.0) == Decimal("1000.00")


def test_compute_recurring_period():
    start = datetime(2026, 1, 31, 10, 0, tzinfo=timezone.utc)
    p_start, p_end = compute_recurring_period("RECURRING", "month", 1, start)
    assert p_start == start
    # Clamps Jan 31 + 1 month cleanly to Feb 28 (non-leap 2026)
    assert p_end == datetime(2026, 2, 28, 10, 0, tzinfo=timezone.utc)

    w_start, w_end = compute_recurring_period("RECURRING", "week", 2, start)
    assert w_start == start
    assert (w_end - w_start).days == 14

    assert compute_recurring_period("ONE_TIME", "month", 1, start) == (None, None)


def test_build_service_details_snapshot():
    svc = ServiceDomain(
        id=uuid4(),
        provider_id=uuid4(),
        service_name="AC Maintenance",
        pricing_type="RECURRING",
        billing_interval="month",
        billing_interval_count=1,
        service_location_mode="onsite",
        duration="2h",
        pre_payment=True,
        pre_payment_percent=25.0,
    )
    breakdown = BookingPriceBreakdown(
        unit_price=Decimal("400.00"),
        discount_str=None,
        sub_total=Decimal("400.00"),
        coupon_code=None,
        tax_list=[],
        total_tax=Decimal("0.00"),
        full_total=Decimal("400.00"),
        due_now=Decimal("100.00"),
        pre_payment_amount=Decimal("100.00"),
        remaining_amount=Decimal("300.00"),
    )
    snap = build_service_details_snapshot(svc, breakdown)
    assert snap["pricingType"] == "RECURRING"
    assert snap["billingInterval"] == "month"
    assert snap["prePayment"] is True
    assert snap["fullTotalAmount"] == 400.0
    assert snap["prePaymentAmount"] == 100.0
    assert snap["remainingAmount"] == 300.0
