"""Chapa transaction fee: the active `country_tax` row whose name contains "chapa".

The booking or top-up amount stays on the payment row. The customer is charged
`base + fee` at Chapa. No active row means no fee.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.config import CountryTax

_CENT = Decimal("0.01")


@dataclass(frozen=True)
class ChapaCharge:
    base: Decimal
    fee: Decimal

    @property
    def total(self) -> Decimal:
        return self.base + self.fee


def is_chapa_fee_name(name: str | None) -> bool:
    """Whether a `country_tax` row is the Chapa fee rather than a tax."""
    return "chapa" in (name or "").lower()


async def chapa_charge(db: AsyncSession, base: Decimal) -> ChapaCharge:
    """Work out what to charge at Chapa so that `base` is what gets credited."""
    base = Decimal(base).quantize(_CENT, rounding=ROUND_HALF_UP)
    tax = (
        await db.execute(
            select(CountryTax)
            .where(CountryTax.active.is_(True), CountryTax.name.ilike("%chapa%"))
            .order_by(CountryTax.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    value = Decimal(tax.value or 0) if tax is not None else Decimal("0")
    if value <= 0:
        return ChapaCharge(base=base, fee=Decimal("0.00"))
    fee = value if tax.is_fix else base * value / 100
    return ChapaCharge(base=base, fee=fee.quantize(_CENT, rounding=ROUND_HALF_UP))
