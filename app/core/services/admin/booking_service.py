"""Service for Admin Bookings lifecycle, status transitions, commissions, and payments."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from app.config import settings
from app.core.notifications.fcm import FCMService, get_fcm_service
from app.core.security.admin_deps import AdminContext
from app.core.services import chapa_client
from app.core.services.admin.audit_service import AdminAuditService
from app.domain.booking import (
    BookingDetailDomain,
    BookingDocumentDomain,
    BookingTransitionResultDomain,
    BookingWalletLedgerItemDomain,
    CommissionConfigDomain,
)
from app.persistence.repositories.booking_admin_repo import BookingAdminRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_repo import ServiceRepository
from app.persistence.sqlalchemy.models.booking import BookedService
from app.persistence.sqlalchemy.models.finance import Payment, WalletTransaction
from app.persistence.sqlalchemy.models.identity import Customer, Provider
from app.persistence.sqlalchemy.models.social import Notification


class BookingAdminService:
    def __init__(
        self,
        booking_repo: BookingAdminRepository,
        provider_repo: ProviderRepository,
        customer_repo: CustomerRepository,
        service_repo: ServiceRepository,
        audit_service: AdminAuditService,
        fcm_service: FCMService | None = None,
    ) -> None:
        self.booking_repo = booking_repo
        self.provider_repo = provider_repo
        self.customer_repo = customer_repo
        self.service_repo = service_repo
        self.audit_service = audit_service
        self.fcm_service = fcm_service or get_fcm_service()

    async def list_bookings(
        self,
        statuses: list[str] | None = None,
        include_archived: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> list[BookingDetailDomain]:
        return await self.booking_repo.list_bookings(
            statuses=statuses,
            include_archived=include_archived,
            offset=offset,
            limit=limit,
        )

    # Clearance / recurring commission rules (same as admin web booking-admin-commission.ts).
    CLEARANCE_UNDER = 20000.0
    CLEARANCE_FEE_UNDER = 1000.0
    CLEARANCE_FEE_AT_OR_ABOVE = 2000.0
    CLEARANCE_AGREEMENT_PCT_EREFT = 30.0
    CLEARANCE_AGREEMENT_PCT_OTHER = 15.0
    BOOKING_DOC_TYPES = {
        "health",
        "fdre_police",
        "guarantor_teyaz",
        "both_side_agreement",
        "payment_policy",
    }

    @classmethod
    def is_ereft_company(cls, company_name: str | None) -> bool:
        return "ereft" in (company_name or "").strip().lower()

    @classmethod
    def suggest_clearance(
        cls,
        provider_salary: float,
        from_ereft: bool,
        payment_plan: str,
        is_first_month: bool = True,
    ) -> dict[str, float]:
        salary = max(0.0, round(float(provider_salary), 2))
        platform_fee = (
            cls.CLEARANCE_FEE_UNDER
            if salary < cls.CLEARANCE_UNDER
            else cls.CLEARANCE_FEE_AT_OR_ABOVE
        )
        customer_monthly = round(salary + platform_fee, 2)
        pct = cls.CLEARANCE_AGREEMENT_PCT_EREFT if from_ereft else cls.CLEARANCE_AGREEMENT_PCT_OTHER
        agreement_rate = pct / 100.0
        agreement_fee = round(agreement_rate * salary, 2) if is_first_month else 0.0
        first_month_total = round(customer_monthly + agreement_fee, 2)
        half_monthly = round(customer_monthly * 0.5, 2)
        base = half_monthly if payment_plan == "half" else customer_monthly
        return {
            "platformFee": platform_fee,
            "customerMonthly": customer_monthly,
            "agreementFee": agreement_fee,
            "agreementRate": agreement_rate,
            "firstDayDue": round(base + agreement_fee, 2),
            "biweeklyDue": half_monthly,
            "monthStartDue": customer_monthly,
            "firstMonthTotal": first_month_total,
        }

    @classmethod
    def compute_clearance_meta(
        cls,
        provider_salary: float,
        payment_plan: str,
        from_ereft: bool,
        reminder_log: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        suggestion = cls.suggest_clearance(
            provider_salary, from_ereft, payment_plan, is_first_month=True
        )
        meta: dict[str, Any] = {
            "providerSalary": round(float(provider_salary), 2),
            "paymentPlan": payment_plan,
            "fromEreft": from_ereft,
            "customerMonthly": suggestion["customerMonthly"],
            "platformFee": suggestion["platformFee"],
            "agreementFeeFirstMonth": suggestion["agreementFee"],
        }
        if reminder_log is not None:
            meta["reminderLog"] = reminder_log
        return meta

    def _enrich_clearance(self, b: BookingDetailDomain) -> None:
        meta = dict(b.clearance_meta) if isinstance(b.clearance_meta, dict) else None
        from_ereft = bool(meta.get("fromEreft")) if meta else False
        if not from_ereft:
            from_ereft = self.is_ereft_company(b.company_name)
        b.from_ereft = from_ereft
        if meta:
            meta["fromEreft"] = from_ereft
            b.clearance_meta = meta
            salary = meta.get("providerSalary")
            plan = meta.get("paymentPlan") if meta.get("paymentPlan") in ("half", "full") else "half"
            if salary is not None:
                b.clearance_suggestion = self.suggest_clearance(
                    float(salary), from_ereft, plan, is_first_month=True
                )

    async def get_booking(self, booking_id: UUID) -> BookingDetailDomain:
        b = await self.booking_repo.get_by_id_enriched(booking_id)
        if not b:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        self._enrich_clearance(b)
        return b

    async def create_booking(
        self,
        provider_id: UUID,
        service_id: UUID,
        customer_id: UUID,
        booking_date: datetime,
        quantity: int = 1,
        description: str | None = None,
        payment_path: str = "pay_later",
        booking_address: dict[str, Any] | None = None,
        coupon_id: int | None = None,
        coupon_code: str | None = None,
        unit_price: float | None = None,
        ctx: AdminContext | None = None,
    ) -> BookingDetailDomain:
        provider = await self.provider_repo.get_by_id(provider_id)
        if not provider:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

        customer, _ = await self.customer_repo.get_by_id(customer_id), None
        if not customer:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        service = await self.service_repo.get_by_id(service_id)
        if not service:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found")

        price_val = unit_price if unit_price is not None else float(service.price)
        total_amt = round(price_val * quantity, 2)

        payment_completed = False
        payment_status_val = "pending_payment"
        now = datetime.now(timezone.utc)
        booking_id = uuid4()
        payment_id = uuid4()

        if payment_path == "wallet":
            if (customer.wallet_amount or 0.0) < total_amt:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Insufficient wallet balance. Required: {total_amt}, Available: {customer.wallet_amount}",
                )
            new_bal = round(float(customer.wallet_amount or 0.0) - total_amt, 2)
            await self.customer_repo.update(customer_id, {"wallet_amount": Decimal(str(new_bal))})

            tx = WalletTransaction(
                id=uuid4(),
                user_id=customer.user_id,
                customer_id=customer_id,
                amount=Decimal(str(total_amt)).quantize(Decimal("0.01")),
                is_credit=False,
                payment_type="wallet",
                type="booking_payment",
                transaction_id=str(booking_id),
                note=f"Payment for booking {booking_id}",
                created_date=now,
            )
            self.booking_repo.session.add(tx)
            payment_completed = True
            payment_status_val = "payment_completed"
        elif payment_path == "mark_paid":
            payment_completed = True
            payment_status_val = "payment_completed"

        # Create BookedService entity
        booking_entity = BookedService(
            id=booking_id,
            provider_id=provider_id,
            customer_id=customer_id,
            service_id=service_id,
            service_name=service.service_name,
            price=Decimal(str(price_val)),
            total_amount=Decimal(str(total_amt)),
            sub_total=Decimal(str(total_amt)),
            quantity=quantity,
            booking_date=booking_date,
            payment_completed=payment_completed,
            payment_status=payment_status_val,
            payment_type=payment_path,
            status="pending",
            description=description,
            booking_address=booking_address,
            tax_list=[],
            created_at=now,
            is_archived=False,
        )
        self.booking_repo.session.add(booking_entity)

        # Create Payment entity when paid upfront (pay_later creates Payment on collection/verify)
        if payment_completed:
            payment_entity = Payment(
                id=payment_id,
                booking_id=booking_id,
                customer_id=customer_id,
                amount=Decimal(str(total_amt)),
                currency="ETB",
                status=payment_status_val,
                payment_method=payment_path,
                provider="wallet" if payment_path == "wallet" else "admin",
                provider_ref=f"admin:{booking_id}" if payment_path == "mark_paid" else None,
                created_at=now,
                updated_at=now,
            )
            self.booking_repo.session.add(payment_entity)

        # In-app notification to provider
        notif = Notification(
            id=uuid4(),
            user_id=provider.user_id,
            booking_id=booking_id,
            provider_id=provider_id,
            recipient_role="provider",
            title="New Booking Request",
            body=f"New booking received for {service.service_name}",
            type="booking_created",
            is_read=False,
            created_at=now,
        )
        self.booking_repo.session.add(notif)
        await self.booking_repo.session.flush()

        if provider.fcm_token:
            await self.fcm_service.send_to_token(
                token=provider.fcm_token,
                title="New Booking Request",
                body=f"New booking received for {service.service_name}",
                data={"route": f"/bookings/{booking_id}", "booking_id": str(booking_id)},
            )

        await self.audit_service.log_action(
            action="create",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Created booking of {total_amt} ETB for {service.service_name}",
            ctx=ctx,
        )

        return await self.get_booking(booking_id)

    async def update_status(
        self,
        booking_id: UUID,
        new_status: str,
        apply_commission: bool = True,
        commission_percent: float | None = 10.0,
        notify_provider: bool = True,
        notify_customer: bool = True,
        ctx: AdminContext | None = None,
    ) -> BookingTransitionResultDomain:
        booking = await self.get_booking(booking_id)
        if booking.status == new_status:
            return BookingTransitionResultDomain(ok=True, status=new_status, unchanged=True)

        now = datetime.now(timezone.utc)
        provider_payout: float | None = None
        customer_refund: float | None = None
        admin_comm: float | None = None

        if new_status == "completed":
            comm_rate = min(100.0, max(0.0, commission_percent if commission_percent is not None else 10.0))
            admin_comm = round(booking.total_amount * (comm_rate / 100.0), 2) if apply_commission else 0.0
            payout = round(booking.total_amount - admin_comm, 2)
            provider_payout = payout

            # Credit provider wallet
            prov = await self.provider_repo.get_by_id(booking.provider_id)
            if prov:
                try:
                    cur_amt = float(prov.wallet_amount or 0.0)
                except (ValueError, TypeError):
                    cur_amt = 0.0
                new_prov_bal = round(cur_amt + payout, 2)
                await self.provider_repo.update(booking.provider_id, {"wallet_amount": Decimal(str(new_prov_bal))})

                tx = WalletTransaction(
                    id=uuid4(),
                    user_id=prov.user_id,
                    provider_id=booking.provider_id,
                    amount=Decimal(str(payout)).quantize(Decimal("0.01")),
                    is_credit=True,
                    payment_type="payout",
                    type="booking_payout",
                    transaction_id=str(booking_id),
                    note=f"Payout for completed booking {booking_id} (Commission: {admin_comm} ETB)",
                    created_date=now,
                )
                self.booking_repo.session.add(tx)

            await self.booking_repo.update_status(booking_id, new_status, admin_commission=admin_comm)

        elif new_status == "rejected":
            if booking.payment_completed and booking.customer_id:
                customer = await self.customer_repo.get_by_id(booking.customer_id)
                if customer:
                    cur_cust_bal = float(customer.wallet_amount or 0.0)
                    new_cust_bal = round(cur_cust_bal + booking.total_amount, 2)
                    customer_refund = booking.total_amount
                    await self.customer_repo.update(
                        booking.customer_id, {"wallet_amount": Decimal(str(new_cust_bal))}
                    )

                    tx = WalletTransaction(
                        id=uuid4(),
                        user_id=customer.user_id,
                        customer_id=booking.customer_id,
                        amount=Decimal(str(booking.total_amount)).quantize(Decimal("0.01")),
                        is_credit=True,
                        payment_type="refund",
                        type="booking_refund",
                        transaction_id=str(booking_id),
                        note=f"Refund for rejected booking {booking_id}",
                        created_date=now,
                    )
                    self.booking_repo.session.add(tx)

            await self.booking_repo.update_status(booking_id, new_status)

        else:
            await self.booking_repo.update_status(booking_id, new_status)

        # Notify via FCM if enabled
        if notify_provider:
            prov = await self.provider_repo.get_by_id(booking.provider_id)
            if prov and prov.fcm_token:
                await self.fcm_service.send_to_token(
                    token=prov.fcm_token,
                    title=f"Booking Status: {new_status.replace('_', ' ').capitalize()}",
                    body=f"Booking {booking_id} has been marked as {new_status}.",
                    data={"route": f"/bookings/{booking_id}", "booking_id": str(booking_id)},
                )

        if notify_customer and booking.customer_id:
            cust = await self.customer_repo.get_by_id(booking.customer_id)
            if cust and cust.fcm_token:
                await self.fcm_service.send_to_token(
                    token=cust.fcm_token,
                    title=f"Booking Update: {new_status.replace('_', ' ').capitalize()}",
                    body=f"Your booking for {booking.service_name} status is now {new_status}.",
                    data={"route": f"/bookings/{booking_id}", "booking_id": str(booking_id)},
                )

        await self.audit_service.log_action(
            action="update_status",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Updated booking status from '{booking.status}' to '{new_status}'",
            metadata={"new_status": new_status, "payout": provider_payout, "refund": customer_refund},
            ctx=ctx,
        )

        return BookingTransitionResultDomain(
            ok=True,
            status=new_status,
            unchanged=False,
            provider_payout=provider_payout,
            customer_refund=customer_refund,
        )

    async def update_note(
        self,
        booking_id: UUID,
        admin_note: str | None,
        ctx: AdminContext | None = None,
    ) -> BookingDetailDomain:
        updated = await self.booking_repo.update_note(booking_id, admin_note)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        await self.audit_service.log_action(
            action="booking.follow_up",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Updated admin follow-up note for booking {booking_id}",
            ctx=ctx,
        )
        return await self.get_booking(booking_id)

    async def patch_booking(
        self,
        booking_id: UUID,
        *,
        provider_id: UUID | None = None,
        customer_id: UUID | None = None,
        clearance_meta: dict[str, Any] | None = None,
        admin_commission: float | None = None,
        hire_stage: str | None = None,
        testing_started_at: datetime | None = None,
        testing_ends_at: datetime | None = None,
        admin_note: str | None = None,
        ctx: AdminContext | None = None,
    ) -> BookingDetailDomain:
        booking = await self.get_booking(booking_id)
        values: dict[str, Any] = {}

        if admin_commission is not None:
            if admin_commission < 0:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="adminCommission cannot be negative",
                )
            values["admin_commission"] = Decimal(str(admin_commission))

        if hire_stage is not None:
            if hire_stage not in {"upcoming", "testing", "hired", "cancelled"}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="hireStage must be one of: upcoming, testing, hired, cancelled",
                )
            values["hire_stage"] = hire_stage
            if hire_stage == "cancelled":
                current_stage = booking.hire_stage
                values["hire_cancelled_from"] = (
                    current_stage
                    if current_stage in {"upcoming", "testing", "hired"}
                    else "upcoming"
                )

        testing_start = testing_started_at or booking.testing_started_at
        testing_end = testing_ends_at or booking.testing_ends_at
        if hire_stage == "testing":
            now = datetime.now(timezone.utc)
            if testing_start is None and testing_end is None:
                testing_start = now
                testing_end = now + timedelta(days=2)
            elif testing_start is None:
                testing_start = testing_end - timedelta(days=2)
            elif testing_end is None:
                testing_end = testing_start + timedelta(days=2)
        if testing_started_at is not None:
            values["testing_started_at"] = testing_start
        if testing_ends_at is not None:
            values["testing_ends_at"] = testing_end
        if hire_stage == "testing":
            if values.get("testing_started_at") is None and booking.testing_started_at is None:
                values["testing_started_at"] = testing_start
            if values.get("testing_ends_at") is None and booking.testing_ends_at is None:
                values["testing_ends_at"] = testing_end
        if testing_start is not None and testing_end is not None:
            start_cmp = (
                testing_start.replace(tzinfo=timezone.utc)
                if testing_start.tzinfo is None
                else testing_start
            )
            end_cmp = (
                testing_end.replace(tzinfo=timezone.utc)
                if testing_end.tzinfo is None
                else testing_end
            )
            if end_cmp < start_cmp:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="testingEndsAt must be on or after testingStartedAt",
                )

        if admin_note is not None:
            note = admin_note.strip()
            if note:
                previous_note = (booking.admin_note or "").strip()
                values["admin_note"] = f"{previous_note}\n{note}" if previous_note else note

        if provider_id is not None and provider_id != booking.provider_id:
            provider = await self.provider_repo.get_by_id(provider_id)
            if not provider:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
            values["provider_id"] = provider_id

        if customer_id is not None and customer_id != booking.customer_id:
            customer = await self.customer_repo.get_by_id(customer_id)
            if not customer:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
            values["customer_id"] = customer_id

        if clearance_meta is not None:
            try:
                salary = float(clearance_meta.get("providerSalary"))
            except (TypeError, ValueError):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="providerSalary must be a number",
                )
            if salary < 0:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="providerSalary cannot be negative",
                )
            plan = clearance_meta.get("paymentPlan")
            if plan not in ("half", "full"):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="paymentPlan must be 'half' or 'full'",
                )
            existing_meta = booking.clearance_meta if isinstance(booking.clearance_meta, dict) else {}
            from_ereft = bool(existing_meta.get("fromEreft")) or self.is_ereft_company(
                booking.company_name
            )
            computed = self.compute_clearance_meta(
                salary,
                plan,
                from_ereft,
                reminder_log=existing_meta.get("reminderLog") if isinstance(existing_meta.get("reminderLog"), dict) else None,
            )
            values["clearance_meta"] = computed
            values["admin_commission"] = Decimal(str(computed["platformFee"]))

        if not values:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No booking changes provided",
            )

        updated = await self.booking_repo.update_fields(booking_id, values)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        await self.audit_service.log_action(
            action="booking.update",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Updated booking {booking_id}",
            metadata={"fields": sorted(values.keys())},
            ctx=ctx,
        )
        return await self.get_booking(booking_id)

    async def list_documents(self, booking_id: UUID) -> list[BookingDocumentDomain]:
        await self.get_booking(booking_id)
        return await self.booking_repo.list_documents(booking_id)

    async def add_document(
        self,
        booking_id: UUID,
        *,
        doc_type: str,
        storage_url: str,
        file_name: str | None = None,
        ctx: AdminContext | None = None,
    ) -> BookingDocumentDomain:
        doc_type = (doc_type or "").strip()
        storage_url = (storage_url or "").strip()
        if doc_type not in self.BOOKING_DOC_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"docType must be one of: {', '.join(sorted(self.BOOKING_DOC_TYPES))}",
            )
        if not storage_url:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="storageUrl is required",
            )
        await self.get_booking(booking_id)
        doc = await self.booking_repo.upsert_document(
            booking_id, doc_type, storage_url, (file_name or "").strip() or None
        )
        await self.audit_service.log_action(
            action="booking.document_upload",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Uploaded {doc_type} document for booking {booking_id}",
            ctx=ctx,
        )
        return doc

    async def delete_document(
        self,
        booking_id: UUID,
        doc_id: UUID,
        ctx: AdminContext | None = None,
    ) -> None:
        await self.get_booking(booking_id)
        deleted = await self.booking_repo.delete_document(booking_id, doc_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        await self.audit_service.log_action(
            action="booking.document_delete",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Deleted document {doc_id} from booking {booking_id}",
            ctx=ctx,
        )

    async def delete_booking(
        self,
        booking_id: UUID,
        ctx: AdminContext | None = None,
    ) -> None:
        await self.get_booking(booking_id)
        deleted = await self.booking_repo.delete_booking_cascade(booking_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        await self.audit_service.log_action(
            action="delete",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Deleted booking {booking_id}",
            ctx=ctx,
        )

    async def initiate_payment(
        self,
        booking_id: UUID,
        phone_number: str | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        b = await self.get_booking(booking_id)
        if b.payment_completed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Booking payment has already been completed",
            )

        ref = f"bkg-{booking_id.hex[:8]}-{secrets.token_hex(4)}"
        customer_email = getattr(b, "customer_email", None)
        customer_name = getattr(b, "customer_name", None) or "Customer"
        parts = customer_name.split()
        first_name = parts[0] if parts else "Customer"
        last_name = parts[-1] if len(parts) > 1 else "User"
        callback_url = settings.CHAPA_CALLBACK_URL or None

        init_res = await chapa_client.initialize_transaction(
            amount=b.total_amount,
            currency="ETB",
            email=customer_email,
            first_name=first_name,
            last_name=last_name,
            tx_ref=ref,
            phone_number=phone_number,
            callback_url=callback_url,
            return_url=settings.CHAPA_RETURN_URL,
            customization={"title": f"Booking Payment #{str(booking_id)[:8]}"},
        )
        checkout_url = init_res.checkout_url

        await self.audit_service.log_action(
            action="initiate_payment",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Initiated Chapa payment ({b.total_amount} ETB) for booking {booking_id}",
            metadata={"tx_ref": ref, "amount": b.total_amount},
            ctx=ctx,
        )

        return {
            "status": "success",
            "checkout_url": checkout_url,
            "tx_ref": ref,
            "booking_id": booking_id,
            "amount": b.total_amount,
        }

    async def verify_payment(
        self,
        booking_id: UUID,
        tx_ref: str | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        b = await self.get_booking(booking_id)
        if b.payment_completed:
            return {
                "status": "success",
                "already_paid": True,
                "booking_id": str(booking_id),
                "message": "Payment already verified",
            }

        secret = (settings.CHAPA_SECRET_KEY or "").strip()
        if secret and tx_ref:
            chapa_res = await chapa_client.verify_tx_ref(tx_ref)
            if chapa_res.amount < Decimal(str(b.total_amount)):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Paid amount ({chapa_res.amount}) is less than booking total ({b.total_amount})",
                )

        await self.booking_repo.mark_payment_completed(
            booking_id,
            payment_method="chapa",
            tx_ref=tx_ref,
            provider="chapa",
        )

        await self.audit_service.log_action(
            action="verify_payment",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Verified payment for booking {booking_id}",
            ctx=ctx,
        )

        return {
            "status": "success",
            "booking_id": str(booking_id),
            "amount": b.total_amount,
            "message": "Payment verified successfully",
        }

    async def recollect_payment(
        self,
        booking_id: UUID,
        mode: str,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        b = await self.get_booking(booking_id)
        if mode == "wallet":
            if not b.customer_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Booking has no customer")
            from app.core.services import ledger

            amt = Decimal(str(b.total_amount or 0)).quantize(Decimal("0.01"))
            if amt > 0:
                cust = await self.customer_repo.get_by_id(b.customer_id)
                if not cust:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
                bal = ledger.parse_money(cust.wallet_amount)
                if amt > bal:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Insufficient wallet balance. Required: {amt}, Available: {bal}",
                    )
                await ledger.apply_ledger(
                    self.booking_repo.session,
                    kind="customer",
                    owner_id=b.customer_id,
                    user_id=cust.user_id,
                    amount=amt,
                    is_credit=False,
                    note="Recollected booking payment via wallet",
                    transaction_id=str(booking_id),
                    payment_type="wallet",
                )
        await self.booking_repo.mark_payment_completed(
            booking_id,
            payment_method=mode,
            provider="wallet" if mode == "wallet" else "admin",
        )

        await self.audit_service.log_action(
            action="recollect_payment",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=f"Re-collected payment for booking {booking_id} via {mode}",
            ctx=ctx,
        )

        return {"ok": True, "mode": mode, "amount": b.total_amount}

    @staticmethod
    def _compute_hybrid_settlement(
        job_total: float,
        platform_collected: float,
        cash_to_provider: float | None = None,
        commission_percent: float | None = None,
        commission_amount: float | None = None,
    ) -> dict[str, float] | None:
        def money(value: float) -> float:
            return round(value * 100) / 100 if value == value else 0.0  # NaN guard

        job = money(job_total)
        platform = money(platform_collected)
        if not (job > 0) or platform < 0 or platform > job + 0.009:
            return None

        cash = (
            money(cash_to_provider)
            if cash_to_provider is not None
            else money(job - platform)
        )
        if abs(platform + cash - job) > 0.02:
            return None

        if commission_amount is not None:
            fee = max(0.0, money(commission_amount))
            percent = money((fee / job) * 100) if job > 0 else 0.0
        else:
            percent = max(0.0, min(100.0, money(commission_percent if commission_percent is not None else 10.0)))
            fee = money(job * (percent / 100.0))

        if fee > platform + 0.009:
            return None

        return {
            "jobTotal": job,
            "platformCollected": platform,
            "cashToProvider": cash,
            "commissionFee": fee,
            "walletCredit": money(platform - fee),
            "commissionPercent": percent,
        }

    async def settle_payment(
        self,
        booking_id: UUID,
        *,
        job_total: float,
        platform_collected: float,
        cash_to_provider: float | None = None,
        commission_percent: float | None = None,
        commission_amount: float | None = None,
        complete_job: bool = False,
        replace_existing_payout: bool = False,
        payment_method: str = "telebirr",
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        settlement = self._compute_hybrid_settlement(
            job_total=job_total,
            platform_collected=platform_collected,
            cash_to_provider=cash_to_provider,
            commission_percent=commission_percent,
            commission_amount=commission_amount,
        )
        if not settlement:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Invalid settlement. Check job total, platform collected, "
                    "cash to provider, and commission."
                ),
            )

        booking = await self.get_booking(booking_id)
        if not booking.customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Booking has no customer",
            )

        now = datetime.now(timezone.utc)
        payment_id = uuid4()
        resolved_method = (payment_method or "telebirr").strip() or "telebirr"
        self.booking_repo.session.add(
            Payment(
                id=payment_id,
                booking_id=booking_id,
                customer_id=booking.customer_id,
                amount=Decimal(str(settlement["platformCollected"])),
                currency="ETB",
                status="payment_completed",
                payment_method=resolved_method,
                provider=resolved_method,
                provider_ref=str(payment_id),
                created_at=now,
                updated_at=now,
            )
        )

        updated = await self.booking_repo.apply_settlement(
            booking_id,
            job_total=settlement["jobTotal"],
            platform_collected=settlement["platformCollected"],
            commission_fee=settlement["commissionFee"],
            payment_id=payment_id,
            complete=complete_job and (booking.status or "").lower() != "completed",
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

        next_status = (updated.status or booking.status or "").strip().lower()
        if complete_job and next_status != "completed":
            next_status = "completed"

        payout: dict[str, Any] = {"skipped": True, "reason": "not_completed"}
        now = datetime.now(timezone.utc)

        if replace_existing_payout:
            existing = await self.booking_repo.get_wallet_ledger_for_booking(booking_id)
            for item in existing:
                if item.is_credit and (item.type or "") in ("booking_payout", "payout"):
                    amount = abs(float(item.amount or 0))
                    if amount <= 0:
                        continue
                    prov = await self.provider_repo.get_by_id(booking.provider_id)
                    if prov:
                        try:
                            cur = float(prov.wallet_amount or 0)
                        except (TypeError, ValueError):
                            cur = 0.0
                        await self.provider_repo.update(
                            booking.provider_id,
                            {"wallet_amount": Decimal(str(round(cur - amount, 2)))},
                        )
                        self.booking_repo.session.add(
                            WalletTransaction(
                                id=uuid4(),
                                user_id=prov.user_id,
                                provider_id=booking.provider_id,
                                amount=Decimal(str(amount)).quantize(Decimal("0.01")),
                                is_credit=False,
                                payment_type="clawback",
                                type="booking_payout_clawback",
                                transaction_id=str(booking_id),
                                note=f"Clawback prior payout for booking {booking_id}",
                                created_date=now,
                            )
                        )

        if next_status in ("completed", "service_completion_approved_by_customer"):
            credit = settlement["walletCredit"]
            prov = await self.provider_repo.get_by_id(booking.provider_id)
            if prov and credit > 0:
                try:
                    cur_amt = float(prov.wallet_amount or 0.0)
                except (TypeError, ValueError):
                    cur_amt = 0.0
                new_bal = round(cur_amt + credit, 2)
                await self.provider_repo.update(
                    booking.provider_id, {"wallet_amount": Decimal(str(new_bal))}
                )
                self.booking_repo.session.add(
                    WalletTransaction(
                        id=uuid4(),
                        user_id=prov.user_id,
                        provider_id=booking.provider_id,
                        amount=Decimal(str(credit)).quantize(Decimal("0.01")),
                        is_credit=True,
                        payment_type="payout",
                        type="booking_payout",
                        transaction_id=str(booking_id),
                        note=(
                            f"Hybrid settlement payout for booking {booking_id} "
                            f"(Commission: {settlement['commissionFee']} ETB)"
                        ),
                        created_date=now,
                    )
                )
                payout = {"skipped": False, "amount": credit, "walletAmount": new_bal}
            elif credit <= 0:
                payout = {"skipped": True, "reason": "zero_wallet_credit"}
            else:
                payout = {"skipped": True, "reason": "provider_missing"}

        await self.audit_service.log_action(
            action="settle_payment",
            resource_type="booking",
            resource_id=str(booking_id),
            summary=(
                f"Settled booking hybrid payment (platform ETB {settlement['platformCollected']:.2f}, "
                f"wallet ETB {settlement['walletCredit']:.2f})"
            ),
            ctx=ctx,
            metadata={"settlement": settlement, "payout": payout, "status": next_status},
        )

        return {
            "ok": True,
            "settlement": {
                "jobTotal": settlement["jobTotal"],
                "platformCollected": settlement["platformCollected"],
                "cashToProvider": settlement["cashToProvider"],
                "commissionFee": settlement["commissionFee"],
                "walletCredit": settlement["walletCredit"],
            },
            "payout": payout,
            "status": next_status or str(booking.status or ""),
        }

    async def get_wallet_ledger(
        self, booking_id: UUID
    ) -> list[BookingWalletLedgerItemDomain]:
        await self.get_booking(booking_id)
        return await self.booking_repo.get_wallet_ledger_for_booking(booking_id)

    async def get_commission_config(self) -> CommissionConfigDomain:
        return CommissionConfigDomain(
            default_commission_rate=10.0,
            min_commission_rate=0.0,
            max_commission_rate=100.0,
        )

    async def count_badge(self) -> int:
        return await self.booking_repo.count_pending_badge()

