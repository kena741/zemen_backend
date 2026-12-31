"""Pure pricing, prepayment, recurring-period, and snapshot helpers for customer bookings."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.services.chapa_fee import is_chapa_fee_name
from app.domain.catalog import ServiceDomain
from app.domain.exceptions import EntityNotFoundError, ValidationError
from app.persistence.repositories.coupon_repo import CouponRepository
from app.persistence.repositories.tax_repo import CountryTaxRepository

# Country taxes are disabled for now; Chapa gateway fee is still applied at checkout.
ENABLE_COUNTRY_TAXES = False


@dataclass(frozen=True)
class BookingPriceBreakdown:
    """Server-derived monetary breakdown for a customer booking."""

    unit_price: Decimal
    discount_str: str | None
    sub_total: Decimal
    coupon_code: str | None
    tax_list: list[dict[str, Any]]
    total_tax: Decimal
    full_total: Decimal
    due_now: Decimal
    pre_payment_amount: Decimal | None
    remaining_amount: Decimal


def compute_discounted_unit_price(
    price: float, discount_pct: float | None
) -> tuple[Decimal, Decimal]:
    """Return ``(base_unit_price, discounted_effective_unit_price)`` quantized to cents."""
    unit_price = Decimal(str(price)).quantize(Decimal("0.01"))
    pct = (
        Decimal(str(discount_pct))
        if discount_pct is not None and discount_pct > 0
        else Decimal("0")
    )
    if Decimal("0") < pct <= Decimal("100"):
        effective = (unit_price * (Decimal("100") - pct) / Decimal("100")).quantize(
            Decimal("0.01")
        )
    else:
        effective = unit_price
    return unit_price, effective


async def apply_coupon(
    sub_total: Decimal,
    coupon_repo: CouponRepository,
    coupon_code: str | None,
    now: datetime,
) -> tuple[Decimal, str | None]:
    """Validate an optional coupon code and return ``(amount_after_coupon, code)``."""
    if not coupon_code:
        return sub_total, None

    coupon = await coupon_repo.get_by_code(coupon_code.strip())
    if not coupon:
        raise EntityNotFoundError("Coupon", coupon_code)
    if not coupon.active or (coupon.expired_at is not None and coupon.expired_at < now):
        raise ValidationError("This coupon is inactive or has expired.")
    if coupon.min_amount is not None and sub_total < Decimal(str(coupon.min_amount)):
        raise ValidationError(
            f"Minimum order amount for this coupon is {coupon.min_amount}."
        )

    coupon_val = Decimal(str(coupon.amount or 0))
    if coupon.is_fix:
        coupon_discount = min(sub_total, coupon_val)
    else:
        coupon_discount = min(
            sub_total,
            (sub_total * coupon_val / Decimal("100")).quantize(Decimal("0.01")),
        )
    after_coupon = max(
        Decimal("0.00"), (sub_total - coupon_discount).quantize(Decimal("0.01"))
    )
    return after_coupon, coupon.code


async def calculate_taxes(
    taxable_amount: Decimal,
    tax_repo: CountryTaxRepository,
    address_country: str,
) -> tuple[list[dict[str, Any]], Decimal]:
    """Compute matching active country taxes and return ``(tax_list, total_tax)``."""
    if not ENABLE_COUNTRY_TAXES:
        return [], Decimal("0.00")

    taxes = await tax_repo.list_all_taxes()
    tax_list: list[dict[str, Any]] = []
    total_tax = Decimal("0.00")

    for tax in taxes:
        # The Chapa fee is added at checkout, not to the booking price.
        if is_chapa_fee_name(tax.name):
            continue
        if not tax.active:
            continue
        tax_country = (tax.country or "").strip().lower()
        if address_country and tax_country and tax_country != address_country:
            continue
        val = Decimal(str(tax.value or 0))
        tax_amt = (
            val.quantize(Decimal("0.01"))
            if tax.is_fix
            else (taxable_amount * val / Decimal("100")).quantize(Decimal("0.01"))
        )
        total_tax += tax_amt
        tax_list.append(
            {
                "id": tax.id,
                "name": tax.name,
                "value": tax.value,
                "type": tax.type,
                "isFix": tax.is_fix,
                "amount": float(tax_amt),
            }
        )

    return tax_list, total_tax.quantize(Decimal("0.01"))


def compute_prepayment_due(
    full_total: Decimal,
    pre_payment: bool,
    pre_payment_percent: float | None,
) -> Decimal:
    """Return upfront deposit due when service requires partial prepayment."""
    if not pre_payment or pre_payment_percent is None:
        return full_total
    pct = Decimal(str(pre_payment_percent))
    if not (Decimal("0") < pct < Decimal("100")):
        return full_total
    return (full_total * pct / Decimal("100")).quantize(Decimal("0.01"))


def _add_months(dt: datetime, months: int) -> datetime:
    total_months = (dt.year * 12 + (dt.month - 1)) + months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def compute_recurring_period(
    pricing_type: str | None,
    billing_interval: str | None,
    billing_interval_count: int | None,
    booking_date: datetime,
) -> tuple[datetime | None, datetime | None]:
    """Compute ``(current_period_start, current_period_end)`` for recurring services."""
    if (pricing_type or "").upper().strip() != "RECURRING":
        return None, None

    count = max(1, int(billing_interval_count or 1))
    interval = (billing_interval or "month").lower().strip()

    if interval in {"day", "days", "daily"}:
        period_end = booking_date + timedelta(days=count)
    elif interval in {"week", "weeks", "weekly"}:
        period_end = booking_date + timedelta(weeks=count)
    elif interval in {"month", "months", "monthly"}:
        period_end = _add_months(booking_date, count)
    elif interval in {"year", "years", "yearly", "annual", "annually"}:
        period_end = _add_months(booking_date, count * 12)
    else:
        period_end = booking_date + timedelta(days=30 * count)

    return booking_date, period_end


def build_service_details_snapshot(
    service: ServiceDomain, breakdown: BookingPriceBreakdown
) -> dict[str, Any]:
    """Capture immutable pricing/prepayment/schedule metadata at booking time."""
    return {
        "pricingType": service.pricing_type,
        "billingInterval": service.billing_interval,
        "billingIntervalCount": service.billing_interval_count,
        "serviceLocationMode": service.service_location_mode,
        "duration": service.duration,
        "prePayment": bool(service.pre_payment),
        "prePaymentPercent": service.pre_payment_percent,
        "fullTotalAmount": float(breakdown.full_total),
        "prePaymentAmount": (
            float(breakdown.pre_payment_amount)
            if breakdown.pre_payment_amount is not None
            else None
        ),
        "remainingAmount": float(breakdown.remaining_amount),
    }


async def calculate_booking_breakdown(
    *,
    service: ServiceDomain,
    quantity: int,
    coupon_code: str | None,
    booking_address: dict[str, Any],
    coupon_repo: CouponRepository,
    tax_repo: CountryTaxRepository,
    now: datetime,
) -> BookingPriceBreakdown:
    """Compute complete booking price breakdown including coupon, taxes, and prepayment."""
    unit_price, effective_unit = compute_discounted_unit_price(
        service.price, service.discount
    )
    sub_total = (effective_unit * Decimal(quantity)).quantize(Decimal("0.01"))
    after_coupon, applied_coupon_code = await apply_coupon(
        sub_total, coupon_repo, coupon_code, now
    )

    address_country = str(booking_address.get("country") or "").strip().lower()
    tax_list, total_tax = await calculate_taxes(after_coupon, tax_repo, address_country)
    full_total = (after_coupon + total_tax).quantize(Decimal("0.01"))
    due_now = compute_prepayment_due(
        full_total, bool(service.pre_payment), service.pre_payment_percent
    )

    has_deposit = due_now < full_total
    pre_payment_amount = due_now if has_deposit else None
    remaining_amount = max(Decimal("0.00"), (full_total - due_now).quantize(Decimal("0.01")))

    return BookingPriceBreakdown(
        unit_price=unit_price,
        discount_str=str(service.discount) if service.discount is not None else None,
        sub_total=sub_total,
        coupon_code=applied_coupon_code,
        tax_list=tax_list,
        total_tax=total_tax,
        full_total=full_total,
        due_now=due_now,
        pre_payment_amount=pre_payment_amount,
        remaining_amount=remaining_amount,
    )
