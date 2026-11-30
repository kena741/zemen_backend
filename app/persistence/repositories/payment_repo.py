"""Repository for booking payment records (`payments` table)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select

from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.finance import Payment


class PaymentRepository(BaseRepository[Payment, Payment]):
    model = Payment

    def to_domain(self, entity: Payment) -> Payment:
        return entity

    async def get_by_provider_ref(self, provider_ref: str) -> Payment | None:
        ref = (provider_ref or "").strip()
        if not ref:
            return None
        stmt = select(Payment).where(Payment.provider_ref == ref).limit(1)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def create_completed(
        self,
        *,
        booking_id: UUID,
        customer_id: UUID,
        amount: Decimal,
        provider_ref: str,
        payment_method: str = "telebirr",
        provider: str = "telebirr",
        currency: str = "ETB",
        status: str = "payment_completed",
    ) -> Payment:
        now = datetime.now(UTC)
        row = Payment(
            id=uuid4(),
            booking_id=booking_id,
            customer_id=customer_id,
            amount=amount,
            currency=currency,
            status=status,
            payment_method=payment_method,
            provider=provider,
            provider_ref=provider_ref,
            created_at=now,
            updated_at=now,
        )
        await self.create(row)
        return row
