"""Service for recurring booking cycle monitoring and notification triggers."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.services.booking_notifications import notify_booking_event
from app.core.services.notification_service import NotificationService
from app.persistence.repositories.notification_repo import NotificationRepository
from app.persistence.sqlalchemy.models.booking import BookedService


class RecurringBookingService:
    def __init__(
        self,
        session: AsyncSession,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.session = session
        self.notification_service = notification_service or NotificationService(
            NotificationRepository(session)
        )

    async def scan_and_notify_due_cycles(self) -> int:
        now = datetime.now(timezone.utc)
        stmt = (
            update(BookedService)
            .where(
                BookedService.current_period_end.is_not(None),
                BookedService.current_period_end <= now,
                BookedService.next_cycle_due.is_(False),
                BookedService.is_archived.is_(False),
            )
            .values(
                next_cycle_due=True,
                next_cycle_notified_at=now,
            )
            .returning(
                BookedService.id,
                BookedService.customer_id,
                BookedService.service_name,
            )
        )
        res = await self.session.execute(stmt)
        rows = res.all()
        await self.session.commit()

        for booking_id, customer_id, service_name in rows:
            if customer_id is not None:
                await notify_booking_event(
                    self.notification_service,
                    booking_id=booking_id,
                    customer_id=customer_id,
                    recipient_role="customer",
                    notif_type="booking_recurring_due",
                    title="Recurring Service Due",
                    body=f"Your recurring booking for {service_name or 'your service'} is due for the next cycle.",
                )
        return len(rows)

