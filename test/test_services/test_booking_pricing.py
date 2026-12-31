"""Unit tests for customer booking pricing, prepayment, and recurring period helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.services.customer.booking_pricing import (
    BookingPriceBreakdown,
    build_service_details_snapshot,
    calculate_booking_breakdown,
    calculate_taxes,
    compute_discounted_unit_price,
    compute_prepayment_due,
    compute_recurring_period,
)
from app.domain.catalog import ServiceDomain
from app.domain.finance import CountryTaxDomain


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


@pytest.mark.asyncio
async def test_country_taxes_disabled_for_200_with_10_percent_prepayment():
    tax_repo = MagicMock()
    tax_repo.list_all_taxes = AsyncMock(
        return_value=[
            CountryTaxDomain(
                id=5,
                name="VAT",
                country="Ethiopia",
                value=15.0,
                type="percentage",
                is_fix=False,
                active=True,
            )
        ]
    )
    coupon_repo = MagicMock()

    taxes, total_tax = await calculate_taxes(Decimal("200.00"), tax_repo, "ethiopia")
    assert taxes == []
    assert total_tax == Decimal("0.00")

    svc = ServiceDomain(
        id=uuid4(),
        provider_id=uuid4(),
        service_name="Test Service",
        price=200.0,
        pre_payment=True,
        pre_payment_percent=10.0,
    )
    breakdown = await calculate_booking_breakdown(
        service=svc,
        quantity=1,
        coupon_code=None,
        booking_address={"city": "Addis Ababa", "country": "Ethiopia"},
        coupon_repo=coupon_repo,
        tax_repo=tax_repo,
        now=datetime.now(timezone.utc),
    )
    assert breakdown.total_tax == Decimal("0.00")
    assert breakdown.tax_list == []
    assert breakdown.full_total == Decimal("200.00")
    assert breakdown.due_now == Decimal("20.00")
    assert breakdown.pre_payment_amount == Decimal("20.00")
    assert breakdown.remaining_amount == Decimal("180.00")
