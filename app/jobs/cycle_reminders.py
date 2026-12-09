"""Scheduled payment-due + cycle-end reminders (Cloud Scheduler hits admin run endpoint)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.booking_ops_service import BookingOpsAdminService
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
from app.persistence.repositories.provider_repo import ProviderRepository


def build_booking_ops(db: AsyncSession) -> BookingOpsAdminService:
    return BookingOpsAdminService(
        db=db,
        audit_service=AdminAuditService(ActivityLogRepository(db)),
        provider_repo=ProviderRepository(db),
        customer_repo=CustomerRepository(db),
        company_repo=ProviderCompanyRepository(db),
        settings_repo=AppSettingsRepository(db),
    )


async def run_cycle_reminder_cron(
    db: AsyncSession,
    *,
    notify_fn: Any,
    channel: str = "both",
    dry_run: bool = False,
    limit: int = 200,
) -> dict[str, Any]:
    ops = build_booking_ops(db)
    return await ops.run_scheduled_reminders(
        channel=channel,
        dry_run=dry_run,
        limit=limit,
        notify_fn=notify_fn,
        ctx=None,
    )
