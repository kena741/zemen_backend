"""Admin booking ops: clearance, peers, cycle reminders, booking docs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.booking_clearance import (
    BOOKING_DOC_TYPES,
    active_reminder_offset,
    build_clearance_meta,
    build_payment_due_schedule,
    days_until_period_end,
    ensure_recurring_period,
    is_ereft_company_name,
    parse_clearance_meta,
    parse_tiers,
    reminder_label,
)
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.models.booking import BookedService, BookingDocument


class BookingOpsAdminService:
    def __init__(
        self,
        db: AsyncSession,
        audit_service: AdminAuditService,
        provider_repo: ProviderRepository,
        customer_repo: CustomerRepository,
        company_repo: ProviderCompanyRepository,
        settings_repo: AppSettingsRepository,
    ) -> None:
        self.db = db
        self.audit = audit_service
        self.provider_repo = provider_repo
        self.customer_repo = customer_repo
        self.company_repo = company_repo
        self.settings_repo = settings_repo

    async def _tiers(self) -> dict[str, Any]:
        setting = await self.settings_repo.get_setting_by_id("commission_tiers")
        return parse_tiers(setting.data if setting else None)

    async def _from_ereft(self, provider_id: UUID) -> bool:
        company = await self.company_repo.get_by_provider_id(provider_id)
        name = getattr(company, "name", None) if company else None
        tiers = await self._tiers()
        return is_ereft_company_name(name, tiers.get("ereftCompanyMatch", "ereft"))

    async def _get_booking(self, booking_id: UUID) -> BookedService:
        res = await self.db.execute(select(BookedService).where(BookedService.id == booking_id))
        booking = res.scalar_one_or_none()
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        return booking

    async def patch_booking(
        self,
        booking_id: UUID,
        *,
        provider_scope: UUID | None = None,
        customer_scope: UUID | None = None,
        clearance_meta: dict[str, Any] | None | object = ...,
        admin_commission: float | None = None,
        admin_note: str | None = None,
        provider_id: UUID | None = None,
        customer_id: UUID | None = None,
        handyman_id: UUID | None | object = ...,
        provider_myself: bool | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        booking = await self._get_booking(booking_id)
        if provider_scope and booking.provider_id != provider_scope:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        if customer_scope and booking.customer_id != customer_scope:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        values: dict[str, Any] = {}

        if admin_note is not None:
            values["admin_note"] = admin_note.strip() or None

        if admin_commission is not None:
            values["admin_commission"] = Decimal(str(admin_commission))

        if clearance_meta is not ...:
            if clearance_meta is None:
                values["clearance_meta"] = None
            else:
                raw = clearance_meta if isinstance(clearance_meta, dict) else {}
                try:
                    salary = float(raw.get("providerSalary"))
                except (TypeError, ValueError):
                    salary = float("nan")
                plan = raw.get("paymentPlan")
                if plan not in ("half", "full") or salary != salary or salary < 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="clearanceMeta.providerSalary and paymentPlan are required",
                    )
                from_ereft = (
                    raw.get("fromEreft") is True
                    if "fromEreft" in raw
                    else await self._from_ereft(booking.provider_id)
                )
                prev = parse_clearance_meta(booking.clearance_meta)
                reminder_log = prev.get("reminderLog") if prev else None
                if isinstance(raw.get("reminderLog"), dict):
                    reminder_log = raw["reminderLog"]
                tiers = await self._tiers()
                next_meta = build_clearance_meta(
                    provider_salary=salary,
                    payment_plan=plan,
                    from_ereft=from_ereft,
                    tiers=tiers,
                    reminder_log=reminder_log,
                )
                values["clearance_meta"] = next_meta
                if admin_commission is None:
                    values["admin_commission"] = Decimal(str(next_meta["platformFee"]))
                period = ensure_recurring_period(
                    service_details=booking.service_details,
                    booking_date=booking.booking_date,
                    created_at=booking.created_at,
                    current_period_start=booking.current_period_start,
                    current_period_end=booking.current_period_end,
                )
                if period:
                    values["current_period_start"] = period[0]
                    values["current_period_end"] = period[1]

        if provider_id is not None and provider_id != booking.provider_id:
            provider = await self.provider_repo.get_by_id(provider_id)
            if not provider:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
            values["provider_id"] = provider_id
            if handyman_id is ...:
                values["handyman_id"] = None
                values["provider_myself"] = True

        if customer_id is not None and customer_id != booking.customer_id:
            customer = await self.customer_repo.get_by_id(customer_id)
            if not customer:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
            values["customer_id"] = customer_id
            values["first_name"] = customer.first_name or booking.first_name
            values["last_name"] = customer.last_name or booking.last_name
            values["phone_number"] = customer.phone or booking.phone_number
            if customer.email is not None:
                values["email"] = customer.email

        if handyman_id is not ...:
            values["handyman_id"] = handyman_id
            if handyman_id is None and provider_myself is None:
                values["provider_myself"] = True
        if provider_myself is not None:
            values["provider_myself"] = provider_myself

        if not values:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields to update")

        await self.db.execute(
            update(BookedService).where(BookedService.id == booking_id).values(**values)
        )
        await self.db.flush()
        booking = await self._get_booking(booking_id)

        await self.audit.log_action(
            action="booking.ops.update",
            resource_type="booked_service",
            resource_id=str(booking_id),
            summary=f"Updated booking ops fields for {booking_id}",
            ctx=ctx,
            metadata={k: str(v) if isinstance(v, UUID) else v for k, v in values.items() if k != "clearance_meta"},
        )
        return self._booking_ops_payload(booking)

    def _booking_ops_payload(self, booking: BookedService) -> dict[str, Any]:
        return {
            "id": str(booking.id),
            "adminCommission": float(booking.admin_commission)
            if booking.admin_commission is not None
            else None,
            "clearanceMeta": booking.clearance_meta,
            "currentPeriodStart": booking.current_period_start.isoformat()
            if booking.current_period_start
            else None,
            "currentPeriodEnd": booking.current_period_end.isoformat()
            if booking.current_period_end
            else None,
            "provider_id": str(booking.provider_id),
            "customer_id": str(booking.customer_id) if booking.customer_id else None,
            "handyman_id": str(booking.handyman_id) if booking.handyman_id else None,
            "admin_note": booking.admin_note,
            "firstName": booking.first_name,
            "lastName": booking.last_name,
        }

    async def list_cycle_reminders(
        self, *, provider_id: UUID | None = None, customer_id: UUID | None = None
    ) -> list[dict[str, Any]]:
        stmt = select(BookedService).where(BookedService.is_archived.is_(False))
        if provider_id:
            stmt = stmt.where(BookedService.provider_id == provider_id)
        if customer_id:
            stmt = stmt.where(BookedService.customer_id == customer_id)
        stmt = stmt.order_by(BookedService.current_period_end.asc().nulls_last())
        rows = (await self.db.execute(stmt)).scalars().all()
        now = datetime.now(timezone.utc)
        horizon = now + timedelta(days=21)
        out: list[dict[str, Any]] = []
        backfills: list[tuple[UUID, datetime, datetime]] = []

        for row in rows:
            had_period = bool(row.current_period_start and row.current_period_end)
            period = ensure_recurring_period(
                service_details=row.service_details,
                booking_date=row.booking_date,
                created_at=row.created_at,
                current_period_start=row.current_period_start,
                current_period_end=row.current_period_end,
            )
            if period and not had_period:
                row.current_period_start, row.current_period_end = period
                backfills.append((row.id, period[0], period[1]))

            period_end = row.current_period_end
            period_start = row.current_period_start or row.booking_date
            clearance = parse_clearance_meta(row.clearance_meta)
            payment_log = (clearance or {}).get("reminderLog") or {}
            cycle_log = row.cycle_reminder_log if isinstance(row.cycle_reminder_log, dict) else {}
            customer_name = f"{row.first_name} {row.last_name}".strip() or "Customer"

            if clearance and period_start:
                dues = build_payment_due_schedule(
                    provider_salary=float(clearance["providerSalary"]),
                    from_ereft=bool(clearance["fromEreft"]),
                    payment_plan=clearance["paymentPlan"],
                    period_start=period_start
                    if period_start.tzinfo
                    else period_start.replace(tzinfo=timezone.utc),
                    period_end=period_end,
                    horizon_days=45,
                )
                for due in dues:
                    due_ms = datetime.fromisoformat(due["dueAt"].replace("Z", "+00:00"))
                    if due_ms < now - timedelta(days=2) or due_ms > horizon:
                        continue
                    log_key = f"payment_due:{due['dueAt'][:10]}"
                    out.append(
                        {
                            "bookingId": str(row.id),
                            "kind": "payment_due",
                            "serviceName": row.service_name or "",
                            "providerId": str(row.provider_id),
                            "customerId": str(row.customer_id) if row.customer_id else None,
                            "customerName": customer_name,
                            "dueAt": due["dueAt"],
                            "amount": due["amount"],
                            "label": due["label"],
                            "daysLeft": int(round((due_ms - now).total_seconds() / 86_400)),
                            "activeMilestone": None,
                            "logEntry": payment_log.get(log_key),
                            "logKey": log_key,
                            "paymentPlan": clearance["paymentPlan"],
                        }
                    )

            if period_end:
                days_left = days_until_period_end(period_end, now)
                milestone = active_reminder_offset(days_left)
                if milestone is not None or (days_left is not None and 0 <= days_left <= 15):
                    log_key = (
                        f"cycle_end:{days_left}" if milestone is None else f"cycle_end:{milestone}"
                    )
                    out.append(
                        {
                            "bookingId": str(row.id),
                            "kind": "cycle_end",
                            "serviceName": row.service_name or "",
                            "providerId": str(row.provider_id),
                            "customerId": str(row.customer_id) if row.customer_id else None,
                            "customerName": customer_name,
                            "dueAt": period_end.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                            "amount": None,
                            "label": (
                                f"{days_left} days to cycle end"
                                if milestone is None
                                else reminder_label(milestone)
                            ),
                            "daysLeft": days_left,
                            "activeMilestone": milestone,
                            "logEntry": None
                            if milestone is None
                            else cycle_log.get(str(milestone)),
                            "logKey": log_key,
                            "paymentPlan": (clearance or {}).get("paymentPlan"),
                        }
                    )

        for booking_id, start, end in backfills:
            await self.db.execute(
                update(BookedService)
                .where(BookedService.id == booking_id)
                .values(current_period_start=start, current_period_end=end)
            )
        if backfills:
            await self.db.flush()

        out.sort(key=lambda r: r.get("dueAt") or "")
        return out

    @staticmethod
    def rows_due_for_auto_send(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Pick reminders that should fire on today's cron run (not yet logged)."""
        due: list[dict[str, Any]] = []
        for row in rows:
            if row.get("logEntry"):
                continue
            kind = row.get("kind")
            if kind == "cycle_end" and row.get("activeMilestone") is not None:
                due.append(row)
            elif kind == "payment_due" and row.get("daysLeft") == 0:
                due.append(row)
        return due

    async def run_scheduled_reminders(
        self,
        *,
        channel: str = "both",
        audience: str = "both",
        dry_run: bool = False,
        limit: int = 200,
        notify_fn: Any,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        rows = await self.list_cycle_reminders()
        candidates = self.rows_due_for_auto_send(rows)[: max(1, min(limit, 500))]
        if dry_run:
            return {
                "ok": True,
                "dryRun": True,
                "candidateCount": len(candidates),
                "sent": 0,
                "failed": 0,
                "candidates": [
                    {
                        "bookingId": r.get("bookingId"),
                        "kind": r.get("kind"),
                        "logKey": r.get("logKey"),
                        "dueAt": r.get("dueAt"),
                        "label": r.get("label"),
                    }
                    for r in candidates
                ],
            }

        sent = 0
        failed = 0
        errors: list[dict[str, str]] = []
        for row in candidates:
            try:
                await self.send_cycle_reminder(
                    UUID(str(row["bookingId"])),
                    kind=str(row.get("kind") or "cycle_end"),
                    channel=channel,
                    offset_days=row.get("activeMilestone"),
                    due_at=row.get("dueAt"),
                    amount=row.get("amount"),
                    label=row.get("label"),
                    audience=audience,
                    notify_fn=notify_fn,
                    ctx=ctx,
                )
                sent += 1
            except Exception as exc:  # ponytail: keep cron batch going; log per-row failure
                failed += 1
                errors.append(
                    {
                        "bookingId": str(row.get("bookingId")),
                        "logKey": str(row.get("logKey")),
                        "error": str(exc),
                    }
                )
        return {
            "ok": failed == 0,
            "dryRun": False,
            "candidateCount": len(candidates),
            "sent": sent,
            "failed": failed,
            "errors": errors[:20],
        }

    async def send_cycle_reminder(
        self,
        booking_id: UUID,
        *,
        kind: str,
        channel: str,
        offset_days: int | None = None,
        due_at: str | None = None,
        amount: float | None = None,
        label: str | None = None,
        audience: str = "both",
        notify_fn: Any,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        booking = await self._get_booking(booking_id)
        service_name = booking.service_name or "your service"
        channel_norm = channel if channel in ("sms", "push", "both") else "both"

        if kind == "cycle_end":
            if offset_days not in CYCLE_REMINDER_OFFSETS_SET:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="offsetDays must be one of: 15,10,5,3,2,0",
                )
            period_end = booking.current_period_end
            title = "Cycle renewal reminder"
            text = (
                f"{reminder_label(offset_days)}: {service_name} renews"
                + (f" on {period_end.date().isoformat()}" if period_end else "")
                + "."
            )
            log_key = f"cycle_end:{offset_days}"
        else:
            due = (due_at or "").strip()
            if not due:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="dueAt is required")
            title = "Payment due reminder"
            amount_bit = f" · {amount} ETB" if amount is not None else ""
            text = f"{(label or 'Payment due').strip()} for {service_name} on {due[:10]}{amount_bit}."
            log_key = f"payment_due:{due[:10]}"

        results: dict[str, Any] = {}
        if audience in ("customer", "both") and booking.customer_id:
            results["customer"] = await notify_fn(
                audience="customer",
                customer_id=booking.customer_id,
                title=title,
                body=text,
                channel=channel_norm,
                route=f"/bookings/{booking_id}",
            )
        if audience in ("provider", "both"):
            results["provider"] = await notify_fn(
                audience="provider",
                provider_id=booking.provider_id,
                title=title,
                body=text,
                channel=channel_norm,
                route=f"/bookings/{booking_id}",
            )

        entry = {
            "sentAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "channel": channel_norm,
            "adminId": str(ctx.admin_id) if ctx and getattr(ctx, "admin_id", None) else None,
        }
        if kind == "cycle_end":
            prev = booking.cycle_reminder_log if isinstance(booking.cycle_reminder_log, dict) else {}
            next_log = {**prev, str(offset_days): entry}
            await self.db.execute(
                update(BookedService)
                .where(BookedService.id == booking_id)
                .values(cycle_reminder_log=next_log)
            )
        else:
            clearance = parse_clearance_meta(booking.clearance_meta)
            if not clearance:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Booking has no clearanceMeta for payment reminder log",
                )
            reminder_log = dict(clearance.get("reminderLog") or {})
            reminder_log[log_key] = entry
            clearance["reminderLog"] = reminder_log
            await self.db.execute(
                update(BookedService)
                .where(BookedService.id == booking_id)
                .values(clearance_meta=clearance)
            )
        await self.db.flush()
        await self.audit.log_action(
            action="booking.reminder.send",
            resource_type="booked_service",
            resource_id=str(booking_id),
            summary=f"Sent {kind} reminder for booking {booking_id}",
            ctx=ctx,
            metadata={"kind": kind, "channel": channel_norm, "logKey": log_key},
        )
        return {"ok": True, "logKey": log_key, "results": results}

    async def list_documents(self, booking_id: UUID) -> dict[str, Any]:
        await self._get_booking(booking_id)
        rows = (
            await self.db.execute(
                select(BookingDocument)
                .where(BookingDocument.booking_id == booking_id)
                .order_by(BookingDocument.created_at.asc())
            )
        ).scalars().all()
        data = [
            {
                "id": str(r.id),
                "type": r.doc_type,
                "url": r.storage_url,
                "fileName": r.file_name,
                "uploadedAt": r.created_at.isoformat() if r.created_at else None,
                "uploadedBy": str(r.uploaded_by) if r.uploaded_by else None,
            }
            for r in rows
        ]
        present = {d["type"] for d in data}
        missing = [t for t in BOOKING_DOC_TYPES if t not in present]
        return {"data": data, "required": list(BOOKING_DOC_TYPES), "missing": missing}

    async def upsert_document(
        self,
        booking_id: UUID,
        *,
        doc_type: str,
        storage_url: str,
        file_name: str | None = None,
        uploaded_by: UUID | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        await self._get_booking(booking_id)
        if doc_type not in BOOKING_DOC_TYPES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid docType")
        if not storage_url.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="storageUrl required")
        existing = (
            await self.db.execute(
                select(BookingDocument).where(
                    BookingDocument.booking_id == booking_id,
                    BookingDocument.doc_type == doc_type,
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if existing:
            existing.storage_url = storage_url.strip()
            existing.file_name = file_name
            existing.uploaded_by = uploaded_by
            doc = existing
        else:
            doc = BookingDocument(
                id=uuid4(),
                booking_id=booking_id,
                doc_type=doc_type,
                storage_url=storage_url.strip(),
                file_name=file_name,
                uploaded_by=uploaded_by,
                created_at=now,
            )
            self.db.add(doc)
        await self.db.flush()
        await self.audit.log_action(
            action="booking.document.upsert",
            resource_type="booking_document",
            resource_id=str(doc.id),
            summary=f"Upserted {doc_type} for booking {booking_id}",
            ctx=ctx,
        )
        return {
            "id": str(doc.id),
            "type": doc.doc_type,
            "url": doc.storage_url,
            "fileName": doc.file_name,
            "uploadedAt": doc.created_at.isoformat() if doc.created_at else None,
        }

    async def delete_document(
        self,
        booking_id: UUID,
        *,
        doc_id: UUID | None = None,
        doc_type: str | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        await self._get_booking(booking_id)
        stmt = select(BookingDocument).where(BookingDocument.booking_id == booking_id)
        if doc_id:
            stmt = stmt.where(BookingDocument.id == doc_id)
        elif doc_type:
            stmt = stmt.where(BookingDocument.doc_type == doc_type)
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="docId or docType required")
        doc = (await self.db.execute(stmt)).scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        await self.db.delete(doc)
        await self.db.flush()
        await self.audit.log_action(
            action="booking.document.delete",
            resource_type="booking_document",
            resource_id=str(doc.id),
            summary=f"Deleted {doc.doc_type} for booking {booking_id}",
            ctx=ctx,
        )
        return {"ok": True}


CYCLE_REMINDER_OFFSETS_SET = {15, 10, 5, 3, 2, 0}
