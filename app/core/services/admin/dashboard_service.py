"""Admin dashboard analytics aggregates."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.booking import BookedService, JobRequest
from app.persistence.sqlalchemy.models.finance import WalletTransaction

DashboardRange = Literal["today", "7d", "30d", "all"]

_CHAPA_DOMESTIC_FEE_RATE = 0.025


def _round_money(value: float) -> float:
    return round(value * 100) / 100


def _parse_amount(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _range_start(range_key: DashboardRange) -> datetime | None:
    if range_key == "all":
        return None
    now = datetime.now(timezone.utc)
    if range_key == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    days = 7 if range_key == "7d" else 30
    return now - timedelta(days=days)


def _note(row: WalletTransaction) -> str:
    return (row.note or "").lower()


def _is_service_listing_upgrade(note: str) -> bool:
    return "service listing plan upgrade" in note or "listing plan upgrade" in note


def _is_featured_request_payment(note: str) -> bool:
    return (
        "featured request payment" in note
        or "featured request" in note
        or ("featured" in note and "payment" in note and "service=" in note)
    )


def _wallet_magnitude(amount: Any) -> float:
    return abs(_parse_amount(amount))


def _is_boost_featured(row: WalletTransaction) -> bool:
    note = _note(row)
    if _is_service_listing_upgrade(note):
        return False
    if _is_featured_request_payment(note):
        return True
    if row.is_credit is not True:
        return False
    return any(k in note for k in ("featured post", "featured psot", "featured", "boost"))


def _boost_amount(row: WalletTransaction) -> float:
    if not _is_boost_featured(row):
        return 0.0
    magnitude = _wallet_magnitude(row.amount)
    if magnitude <= 0:
        return 0.0
    note = _note(row)
    if "net after fee" in note:
        return magnitude
    if _is_featured_request_payment(note):
        return _round_money(magnitude * float(1 - _CHAPA_DOMESTIC_FEE_RATE))
    return magnitude


def _is_activation(row: WalletTransaction) -> bool:
    if row.is_credit is not True:
        return False
    note = _note(row)
    if _is_service_listing_upgrade(note):
        return True
    if _is_boost_featured(row):
        return False
    return "activation" in note or (row.type or "").lower() == "activation"


def _is_ads(row: WalletTransaction) -> bool:
    if row.is_credit is not True:
        return False
    note = _note(row)
    return (
        "banner ad" in note
        or "ad purchase" in note
        or "advertisement" in note
        or (" ad " in note and "admin" not in note)
        or note.startswith("ad ")
    )


def _is_completed_paid_booking(row: BookedService) -> bool:
    status = (row.status or "").strip().lower()
    if status not in ("completed", "service_completion_approved_by_customer"):
        return False
    if row.payment_completed is True:
        return True
    payment_status = (row.payment_status or "").strip().lower()
    return payment_status in ("payment_completed", "completed", "payment_approved_by_admin")


def _booking_commission(row: BookedService) -> float:
    stored = _parse_amount(row.admin_commission)
    if stored > 0:
        return stored
    gross = _parse_amount(row.total_amount if row.total_amount is not None else row.price)
    if gross <= 0:
        return 0.0
    return _round_money(gross * 0.1)


class DashboardAdminService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def analytics(self, range_key: DashboardRange = "30d") -> dict[str, Any]:
        start = _range_start(range_key)

        wallet_stmt = select(WalletTransaction)
        booking_stmt = select(BookedService).where(
            or_(BookedService.is_archived.is_(False), BookedService.is_archived.is_(None))
        )
        job_stmt = select(JobRequest)

        if start is not None:
            wallet_stmt = wallet_stmt.where(WalletTransaction.created_date >= start)
            booking_stmt = booking_stmt.where(BookedService.created_at >= start)
            job_stmt = job_stmt.where(JobRequest.created_at >= start)

        wallets = list((await self.db.execute(wallet_stmt)).scalars().all())
        bookings = list((await self.db.execute(booking_stmt)).scalars().all())
        jobs = list((await self.db.execute(job_stmt)).scalars().all())

        activation_fee = sum(_wallet_magnitude(w.amount) for w in wallets if _is_activation(w))
        boost_featured = sum(_boost_amount(w) for w in wallets)
        ads = sum(_wallet_magnitude(w.amount) for w in wallets if _is_ads(w))
        commission = sum(
            _booking_commission(b) for b in bookings if _is_completed_paid_booking(b) and _booking_commission(b) > 0
        )
        customer_job_post = sum(_parse_amount(j.price) for j in jobs if j.is_paid is True)

        breakdown = {
            "total": _round_money(activation_fee + commission + boost_featured + customer_job_post + ads),
            "activationFee": _round_money(activation_fee),
            "commission": _round_money(commission),
            "boostFeatured": _round_money(boost_featured),
            "customerJobPost": _round_money(customer_job_post),
            "ads": _round_money(ads),
        }

        return {
            "range": range_key,
            "revenueBreakdown": breakdown,
            "totals": {
                "walletRows": len(wallets),
                "bookings": len(bookings),
                "jobRequests": len(jobs),
            },
        }
