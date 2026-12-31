"""Pure booking pricing, phase detection, ownership, and ledger note helpers."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.security.deps import AuthContext
from app.core.services import commission, ledger
from app.persistence.sqlalchemy.models import BookedService

SERVICE_FEE_NOTE = "Service fee debited"
WALLET_TOPUP_NOTE = "Wallet top-up"
WITHDRAWAL_DEBIT_NOTE = "Provider withdrawal approved"
WITHDRAWAL_REFUND_NOTE = "Provider withdrawal reversed"

REFUNDABLE_BOOKING_STATUSES = frozenset(
    {"pending", "accepted", "rejected", "declined", "cancelled"}
)
COMPLETABLE_BOOKING_STATUSES = frozenset(
    {"accepted", "on_the_way", "on_going", "in_progress", "hold", "pending_approval", "pending_extra_payment"}
)


def customer_owns_booking(booking: BookedService | Any, ctx: AuthContext) -> bool:
    return ctx.customer_id is not None and booking.customer_id == ctx.customer_id


def provider_owns_booking(booking: BookedService | Any, ctx: AuthContext) -> bool:
    return ctx.provider_id is not None and booking.provider_id == ctx.provider_id


def short_booking_code(booking_id: UUID) -> str:
    return str(booking_id).replace("-", "")[:6]


def refund_note(booking_id: UUID) -> str:
    return f"Order #{short_booking_code(booking_id)} cancel refund"


def payout_note(booking_id: UUID) -> str:
    return f"Order #{short_booking_code(booking_id)} completed (payout after admin commission)"


def resolve_wallet_payment_note(*, remaining_balance: bool, extra_payment: bool) -> str:
    if remaining_balance:
        return "Remaining balance paid via wallet"
    if extra_payment:
        return "Extra charge paid via wallet"
    return SERVICE_FEE_NOTE


def resolve_full_obligation(
    booking: BookedService | Any,
    *,
    full_obligation: Decimal | None = None,
) -> Decimal | None:
    """Resolve full order obligation from explicit arg, service_details snapshot, or sub_total."""
    if full_obligation is not None and full_obligation > 0:
        return full_obligation
    details = getattr(booking, "service_details", None)
    if isinstance(details, dict) and details.get("fullTotalAmount") is not None:
        return ledger.parse_money(details["fullTotalAmount"])
    sub_total = getattr(booking, "sub_total", None)
    if sub_total is not None:
        parsed = ledger.parse_money(sub_total)
        if parsed > 0:
            return parsed
    return None


def calculate_booking_due(
    booking: BookedService | Any,
    *,
    remaining_balance: bool = False,
    extra_payment: bool = False,
    full_obligation: Decimal | None = None,
    paid_override: Decimal | None = None,
) -> tuple[Decimal, Decimal | None]:
    """Return `(amount_due_now, resolved_full_obligation)` for the requested payment phase."""
    if extra_payment:
        extra = ledger.parse_money(getattr(booking, "extra_charge_amount", None))
        if extra > 0:
            return extra, full_obligation

    if remaining_balance:
        obligation = resolve_full_obligation(booking, full_obligation=full_obligation)
        if obligation is not None and obligation > 0:
            paid = (
                paid_override
                if paid_override is not None and paid_override > 0
                else ledger.parse_money(getattr(booking, "total_amount", None))
            )
            return max(obligation - paid, Decimal("0")), obligation

    return commission.booking_gross(booking), full_obligation


def infer_booking_phase(
    booking: BookedService | Any,
    tx_ref: str,
    *,
    remaining_balance: bool = False,
    extra_payment: bool = False,
) -> tuple[bool, bool]:
    """Determine `(remaining_balance, extra_payment)` from flags, tx_ref prefix/tag, or booking state."""
    if remaining_balance or extra_payment:
        return bool(remaining_balance), bool(extra_payment)

    ref = (tx_ref or "").strip().lower()
    if "-ext-" in ref or ref.startswith("apiext"):
        return False, True
    if "-rem-" in ref or ref.startswith("apirem"):
        return True, False
    if "-init-" in ref or ref.startswith("apiinit"):
        return False, False

    booking_status = (getattr(booking, "status", None) or "").lower()
    if booking_status == "pending_extra_payment" and ledger.parse_money(
        getattr(booking, "extra_charge_amount", None)
    ) > 0:
        return False, True
    if getattr(booking, "payment_completed", False) is True:
        return True, False
    return False, False
