"""Recurring clearance + payment-due schedule (mirrors lolelink-admin main)."""

from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

PaymentPlan = Literal["half", "full"]

DEFAULT_TIERS: dict[str, Any] = {
    "currency": "ETB",
    "ereftCompanyMatch": "ereft",
    "recurring": {"under": 20000, "feeUnder": 1000, "feeAtOrAbove": 2000},
    "firstMonthAgreementPercent": {"ereft": 30, "other": 15},
}

CYCLE_REMINDER_OFFSETS = (15, 10, 5, 3, 2, 0)
BOOKING_DOC_TYPES = (
    "health",
    "fdre_police",
    "guarantor_teyaz",
    "both_side_agreement",
    "payment_policy",
)


def round_money(value: float) -> float:
    return round(value * 100) / 100


def parse_tiers(data: Any | None) -> dict[str, Any]:
    row = data if isinstance(data, dict) else {}
    recurring = row.get("recurring") if isinstance(row.get("recurring"), dict) else {}
    agreement = (
        row.get("firstMonthAgreementPercent")
        if isinstance(row.get("firstMonthAgreementPercent"), dict)
        else {}
    )
    under = float(recurring.get("under") or DEFAULT_TIERS["recurring"]["under"])
    fee_under = float(recurring.get("feeUnder") or DEFAULT_TIERS["recurring"]["feeUnder"])
    fee_at = float(recurring.get("feeAtOrAbove") or DEFAULT_TIERS["recurring"]["feeAtOrAbove"])
    ereft_pct = float(agreement.get("ereft") or 30)
    other_pct = float(agreement.get("other") or 15)
    match = str(row.get("ereftCompanyMatch") or "ereft").strip() or "ereft"
    return {
        "currency": str(row.get("currency") or "ETB"),
        "ereftCompanyMatch": match,
        "recurring": {"under": under, "feeUnder": fee_under, "feeAtOrAbove": fee_at},
        "firstMonthAgreementPercent": {"ereft": ereft_pct, "other": other_pct},
    }


def is_ereft_company_name(name: str | None, match: str = "ereft") -> bool:
    hay = (name or "").strip().lower()
    needle = (match or "").strip().lower()
    return bool(hay and needle and needle in hay)


def platform_fee_from_salary(salary: float, tiers: dict[str, Any] | None = None) -> float:
    cfg = tiers or DEFAULT_TIERS
    amount = salary if salary == salary else 0.0  # NaN guard
    under = float(cfg["recurring"]["under"])
    if amount < under:
        return round_money(float(cfg["recurring"]["feeUnder"]))
    return round_money(float(cfg["recurring"]["feeAtOrAbove"]))


def suggest_recurring_clearance(
    *,
    provider_salary: float,
    from_ereft: bool,
    is_first_month: bool,
    payment_plan: PaymentPlan,
    tiers: dict[str, Any] | None = None,
) -> dict[str, float]:
    cfg = tiers or DEFAULT_TIERS
    salary = max(0.0, float(provider_salary or 0))
    platform_fee = platform_fee_from_salary(salary, cfg)
    customer_monthly = round_money(salary + platform_fee)
    rate = (
        float(cfg["firstMonthAgreementPercent"]["ereft"])
        if from_ereft
        else float(cfg["firstMonthAgreementPercent"]["other"])
    ) / 100.0
    agreement_fee = round_money(rate * salary) if is_first_month else 0.0
    half_monthly = round_money(customer_monthly * 0.5)
    first_day_due = (
        round_money(half_monthly + agreement_fee)
        if payment_plan == "half"
        else round_money(customer_monthly + agreement_fee)
    )
    return {
        "platformFee": platform_fee,
        "customerMonthly": customer_monthly,
        "agreementFee": agreement_fee,
        "agreementRate": rate,
        "firstDayDue": first_day_due,
        "biweeklyDue": half_monthly,
        "monthStartDue": customer_monthly,
        "firstMonthTotal": round_money(customer_monthly + agreement_fee),
    }


def build_clearance_meta(
    *,
    provider_salary: float,
    payment_plan: PaymentPlan,
    from_ereft: bool,
    tiers: dict[str, Any] | None = None,
    reminder_log: dict[str, Any] | None = None,
) -> dict[str, Any]:
    suggestion = suggest_recurring_clearance(
        provider_salary=provider_salary,
        from_ereft=from_ereft,
        is_first_month=True,
        payment_plan=payment_plan,
        tiers=tiers,
    )
    meta: dict[str, Any] = {
        "providerSalary": round_money(provider_salary),
        "paymentPlan": payment_plan,
        "fromEreft": from_ereft,
        "customerMonthly": suggestion["customerMonthly"],
        "platformFee": suggestion["platformFee"],
        "agreementFeeFirstMonth": suggestion["agreementFee"],
    }
    if reminder_log is not None:
        meta["reminderLog"] = reminder_log
    return meta


def parse_clearance_meta(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    try:
        salary = float(value.get("providerSalary"))
    except (TypeError, ValueError):
        return None
    plan = value.get("paymentPlan")
    if plan not in ("half", "full"):
        return None
    def _num(key: str, default: float) -> float:
        try:
            n = float(value.get(key))
            return n if n == n else default
        except (TypeError, ValueError):
            return default

    meta: dict[str, Any] = {
        "providerSalary": salary,
        "paymentPlan": plan,
        "fromEreft": value.get("fromEreft") is True,
        "customerMonthly": _num("customerMonthly", salary),
        "platformFee": _num("platformFee", 0.0),
        "agreementFeeFirstMonth": _num("agreementFeeFirstMonth", 0.0),
    }
    log = value.get("reminderLog")
    if isinstance(log, dict):
        meta["reminderLog"] = log
    return meta


def _add_months_utc(dt: datetime, months: int) -> datetime:
    year = dt.year + (dt.month - 1 + months) // 12
    month = (dt.month - 1 + months) % 12 + 1
    day = min(dt.day, monthrange(year, month)[1])
    return datetime(year, month, day, dt.hour, dt.minute, dt.second, dt.microsecond, tzinfo=timezone.utc)


def build_payment_due_schedule(
    *,
    provider_salary: float,
    from_ereft: bool,
    payment_plan: PaymentPlan,
    period_start: datetime,
    period_end: datetime | None = None,
    horizon_days: int = 45,
    tiers: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    start = period_start if period_start.tzinfo else period_start.replace(tzinfo=timezone.utc)
    end_cap = start + timedelta(days=horizon_days)
    until = max(period_end, end_cap) if period_end is not None else end_cap
    first = suggest_recurring_clearance(
        provider_salary=provider_salary,
        from_ereft=from_ereft,
        is_first_month=True,
        payment_plan=payment_plan,
        tiers=tiers,
    )
    later = suggest_recurring_clearance(
        provider_salary=provider_salary,
        from_ereft=from_ereft,
        is_first_month=False,
        payment_plan=payment_plan,
        tiers=tiers,
    )
    items: list[dict[str, Any]] = []

    def push(due: datetime, amount: float, label: str, includes_agreement: bool) -> None:
        if due > until + timedelta(days=1):
            return
        items.append(
            {
                "dueAt": due.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "kind": "payment_due",
                "amount": amount,
                "label": label,
                "includesAgreementFee": includes_agreement,
            }
        )

    if payment_plan == "half":
        push(start, first["firstDayDue"], "First day · half + agreement", first["agreementFee"] > 0)
        cursor = start + timedelta(days=14)
        first_remainder = True
        while cursor <= until:
            push(
                cursor,
                later["biweeklyDue"],
                "Day 15 · remaining half" if first_remainder else "Biweekly half",
                False,
            )
            first_remainder = False
            cursor += timedelta(days=14)
    else:
        push(start, first["firstDayDue"], "Month start · full + agreement", first["agreementFee"] > 0)
        cursor = _add_months_utc(start, 1)
        while cursor <= until:
            push(cursor, later["monthStartDue"], "Month start · full", False)
            cursor = _add_months_utc(cursor, 1)
    return items


def days_until_period_end(period_end: datetime, now: datetime | None = None) -> int | None:
    now = now or datetime.now(timezone.utc)
    end = period_end if period_end.tzinfo else period_end.replace(tzinfo=timezone.utc)
    start_of_today = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    start_of_end = datetime(end.year, end.month, end.day, tzinfo=timezone.utc)
    return int(round((start_of_end - start_of_today).total_seconds() / 86_400))


def active_reminder_offset(days_left: int | None) -> int | None:
    if days_left is None:
        return None
    return days_left if days_left in CYCLE_REMINDER_OFFSETS else None


def reminder_label(offset: int) -> str:
    if offset == 0:
        return "Final day"
    return f"{offset} days before"


def is_recurring_pricing(service_details: Any) -> bool:
    if not isinstance(service_details, dict):
        return False
    raw = service_details.get("pricing_type") or service_details.get("pricingType")
    return str(raw or "").strip().upper() in {"RECURRING", "RECURRENCE", "SUBSCRIPTION"}


def ensure_recurring_period(
    *,
    service_details: Any,
    booking_date: datetime | None,
    created_at: datetime | None,
    current_period_start: datetime | None,
    current_period_end: datetime | None,
) -> tuple[datetime, datetime] | None:
    if not is_recurring_pricing(service_details):
        return None
    if current_period_start and current_period_end:
        return current_period_start, current_period_end
    start = booking_date or created_at
    if start is None:
        return None
    details = service_details if isinstance(service_details, dict) else {}
    interval = str(
        details.get("billing_interval") or details.get("billingInterval") or "MONTH"
    ).upper()
    count_raw = details.get("billing_interval_count") or details.get("billingIntervalCount") or 1
    try:
        count = max(1, int(count_raw))
    except (TypeError, ValueError):
        count = 1
    if interval in {"WEEK", "WEEKLY"}:
        end = start + timedelta(weeks=count)
    elif interval in {"DAY", "DAILY"}:
        end = start + timedelta(days=count)
    else:
        end = _add_months_utc(start if start.tzinfo else start.replace(tzinfo=timezone.utc), count)
    return start, end
