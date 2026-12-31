"""Repository for booking payment records (`payments` table)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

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

    async def lock(self, payment: Payment) -> None:
        """Lock the row and reload it, so a concurrent confirmation is visible."""
        await self.session.refresh(payment, with_for_update=True)

    async def list_for_booking(self, booking_id: UUID) -> list[Payment]:
        stmt = (
            select(Payment)
            .where(Payment.booking_id == booking_id)
            .order_by(Payment.created_at.asc().nullslast())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def get_latest_completed_for_booking(self, booking_id: UUID) -> Payment | None:
        stmt = (
            select(Payment)
            .where(Payment.booking_id == booking_id, Payment.status == "payment_completed")
            .order_by(Payment.created_at.desc().nullslast())
            .limit(1)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def sum_completed_for_booking(self, booking_id: UUID) -> Decimal:
        stmt = select(func.coalesce(func.sum(Payment.amount), Decimal("0"))).where(
            Payment.booking_id == booking_id,
            Payment.status == "payment_completed",
        )
        res = await self.session.execute(stmt)
        total = res.scalar_one_or_none()
        return Decimal(str(total or "0"))

    async def create_payment(
        self,
        *,
        booking_id: UUID | None,
        customer_id: UUID,
        amount: Decimal,
        payment_method: str,
        provider: str,
        provider_ref: str | None = None,
        currency: str = "ETB",
        status: str = "pending_payment",
    ) -> Payment:
        now = datetime.now(UTC)
        clean_ref = (provider_ref or "").strip() or None
        row = Payment(
            id=uuid4(),
            booking_id=booking_id,
            customer_id=customer_id,
            amount=amount,
            currency=currency,
            status=status,
            payment_method=payment_method,
            provider=provider,
            provider_ref=clean_ref,
            created_at=now,
            updated_at=now,
        )
        await self.create(row)
        return row

    async def create_completed(
        self,
        *,
        booking_id: UUID,
        customer_id: UUID,
        amount: Decimal,
        provider_ref: str | None,
        payment_method: str = "telebirr",
        provider: str = "telebirr",
        currency: str = "ETB",
        status: str = "payment_completed",
    ) -> Payment:
        clean_ref = (provider_ref or "").strip() or None
        if clean_ref is not None:
            existing = await self.get_by_provider_ref(clean_ref)
            if existing is not None:
                if existing.booking_id != booking_id:
                    raise ValueError("provider_ref already used by another booking")
                return existing
        return await self.create_payment(
            booking_id=booking_id,
            customer_id=customer_id,
            amount=amount,
            payment_method=payment_method,
            provider=provider,
            provider_ref=clean_ref,
            currency=currency,
            status=status,
        )

    async def cancel_completed_for_booking(self, booking_id: UUID) -> int:
        """Transition all completed Payment rows for a booking to `payment_cancelled`."""
        now = datetime.now(UTC)
        stmt = (
            update(Payment)
            .where(Payment.booking_id == booking_id, Payment.status == "payment_completed")
            .values(status="payment_cancelled", updated_at=now)
        )
        res = await self.session.execute(stmt)
        return int(res.rowcount or 0)

    async def cancel_other_pending_for_booking(
        self, booking_id: UUID, *, keep_payment_id: UUID
    ) -> int:
        """Cancel superseded `pending_payment` attempts for a booking once one succeeds."""
        now = datetime.now(UTC)
        stmt = (
            update(Payment)
            .where(
                Payment.booking_id == booking_id,
                Payment.status == "pending_payment",
                Payment.id != keep_payment_id,
            )
            .values(status="payment_cancelled", updated_at=now)
        )
        res = await self.session.execute(stmt)
        return int(res.rowcount or 0)

    async def mark_cancelled_by_ref(self, provider_ref: str) -> Payment | None:
        """Mark a pending Payment as `payment_cancelled` by its gateway `provider_ref`."""
        existing = await self.get_by_provider_ref(provider_ref)
        if existing is None or existing.status != "pending_payment":
            return existing
        existing.status = "payment_cancelled"
        existing.updated_at = datetime.now(UTC)
        await self.session.flush()
        return existing

    async def mark_pending_as_completed(
        self,
        payment: Payment,
        *,
        amount: Decimal,
        currency: str,
        payment_method: str,
        provider: str,
    ) -> Payment:
        """Transition an existing pending Payment row to `payment_completed`."""
        payment.status = "payment_completed"
        payment.amount = amount
        payment.currency = currency or payment.currency or "ETB"
        payment.payment_method = payment_method
        payment.provider = provider
        payment.updated_at = datetime.now(UTC)
        await self.session.flush()
        return payment
