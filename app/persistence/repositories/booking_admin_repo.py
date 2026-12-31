"""Repository for Admin Booking queries, joins, and state updates."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update

from app.domain.booking import (
    BookingDetailDomain,
    BookingDocumentDomain,
    BookingWalletLedgerItemDomain,
)
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.booking import BookedService, BookedServiceDocument
from app.persistence.sqlalchemy.models.catalog import Service
from app.persistence.sqlalchemy.models.finance import Payment, WalletTransaction
from app.persistence.sqlalchemy.models.identity import Company, Customer, Provider
from app.persistence.sqlalchemy.models.social import Notification


class BookingAdminRepository(BaseRepository[BookedService, BookingDetailDomain]):
    model = BookedService

    def to_domain(
        self,
        entity: BookedService,
        customer_name: str | None = None,
        customer_phone: str | None = None,
        customer_email: str | None = None,
        provider_name: str | None = None,
        provider_phone: str | None = None,
        provider_email: str | None = None,
        service_title: str | None = None,
        company_name: str | None = None,
        payment_id: str | None = None,
    ) -> BookingDetailDomain:
        cust_name = customer_name or "Customer"
        return BookingDetailDomain(
            id=entity.id,
            provider_id=entity.provider_id,
            customer_id=entity.customer_id,
            service_id=entity.service_id,
            service_name=service_title or entity.service_name,
            customer_name=cust_name,
            customer_phone=customer_phone or "",
            customer_email=customer_email,
            provider_name=provider_name or "Provider",
            provider_phone=provider_phone,
            provider_email=provider_email,
            price=float(entity.price or 0.0),
            total_amount=float(entity.total_amount or entity.price or 0.0),
            sub_total=float(entity.sub_total) if entity.sub_total is not None else None,
            discount=entity.discount,
            service_image=entity.service_image,
            otp=entity.otp,
            start_time=entity.start_time,
            end_time=entity.end_time,
            reason=entity.reason,
            provider_myself=bool(entity.provider_myself),
            extra_charge_amount=entity.extra_charge_amount,
            extra_charge_model=entity.extra_charge_model,
            coupon=entity.coupon,
            current_period_start=entity.current_period_start,
            current_period_end=entity.current_period_end,
            next_cycle_due=bool(entity.next_cycle_due),
            archive_note=entity.archive_note,
            service_proof=entity.service_proof,
            hold_time=entity.hold_time,
            payment_id=payment_id,
            hire_stage=entity.hire_stage,
            testing_started_at=entity.testing_started_at,
            testing_ends_at=entity.testing_ends_at,
            hire_cancelled_from=entity.hire_cancelled_from,
            needs_discussion=entity.needs_discussion,
            clearance_meta=entity.clearance_meta,
            company_name=company_name,
            quantity=entity.quantity,
            booking_date=entity.booking_date,
            payment_completed=entity.payment_completed,
            payment_status=entity.payment_status,
            payment_type=entity.payment_type,
            status=entity.status,
            description=entity.description,
            booking_address=entity.booking_address,
            admin_commission=float(entity.admin_commission) if entity.admin_commission is not None else None,
            admin_note=entity.admin_note,
            is_archived=entity.is_archived,
            created_at=entity.created_at,
        )

    async def list_bookings(
        self,
        statuses: list[str] | None = None,
        include_archived: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> list[BookingDetailDomain]:
        stmt = (
            select(
                BookedService,
                Provider.first_name.label("p_first"),
                Provider.last_name.label("p_last"),
                Provider.user_name.label("p_user"),
                Provider.phone_number.label("p_phone"),
                Provider.email.label("p_email"),
                Customer.first_name.label("c_first"),
                Customer.last_name.label("c_last"),
                Customer.phone.label("c_phone"),
                Customer.email.label("c_email"),
                Service.service_name.label("srv_name"),
            )
            .outerjoin(Provider, BookedService.provider_id == Provider.id)
            .outerjoin(Customer, BookedService.customer_id == Customer.id)
            .outerjoin(Service, BookedService.service_id == Service.id)
        )

        if not include_archived:
            stmt = stmt.where(BookedService.is_archived.is_(False))
        if statuses:
            stmt = stmt.where(BookedService.status.in_(statuses))

        stmt = stmt.order_by(BookedService.created_at.desc()).offset(offset).limit(limit)
        res = await self.session.execute(stmt)

        items: list[BookingDetailDomain] = []
        for (
            b,
            p_first,
            p_last,
            p_user,
            p_phone,
            p_email,
            c_first,
            c_last,
            c_phone,
            c_email,
            srv_name,
        ) in res.all():
            prov_name = f"{p_first or ''} {p_last or ''}".strip() or p_user or "Provider"
            cust_name = f"{c_first or ''} {c_last or ''}".strip() or "Customer"
            items.append(
                self.to_domain(
                    b,
                    customer_name=cust_name,
                    customer_phone=c_phone,
                    customer_email=c_email,
                    provider_name=prov_name,
                    provider_phone=p_phone,
                    provider_email=p_email,
                    service_title=srv_name,
                )
            )
        return items

    async def get_by_id_enriched(self, booking_id: UUID) -> BookingDetailDomain | None:
        payment_id_sq = (
            select(Payment.id)
            .where(Payment.booking_id == BookedService.id)
            .order_by(Payment.created_at.desc().nullslast())
            .limit(1)
            .scalar_subquery()
        )
        stmt = (
            select(
                BookedService,
                Provider.first_name.label("p_first"),
                Provider.last_name.label("p_last"),
                Provider.user_name.label("p_user"),
                Provider.phone_number.label("p_phone"),
                Provider.email.label("p_email"),
                Provider.user_id.label("p_user_id"),
                Customer.first_name.label("c_first"),
                Customer.last_name.label("c_last"),
                Customer.phone.label("c_phone"),
                Customer.email.label("c_email"),
                Customer.user_id.label("c_user_id"),
                Service.service_name.label("srv_name"),
                Company.name.label("co_name"),
                Company.company_name.label("co_company_name"),
                payment_id_sq.label("pay_id"),
            )
            .outerjoin(Provider, BookedService.provider_id == Provider.id)
            .outerjoin(Customer, BookedService.customer_id == Customer.id)
            .outerjoin(Service, BookedService.service_id == Service.id)
            .outerjoin(Company, Company.provider_id == Provider.id)
            .where(BookedService.id == booking_id)
        )
        res = await self.session.execute(stmt)
        row = res.first()
        if not row:
            return None
        (
            b,
            p_first,
            p_last,
            p_user,
            p_phone,
            p_email,
            p_user_id,
            c_first,
            c_last,
            c_phone,
            c_email,
            c_user_id,
            srv_name,
            co_name,
            co_company_name,
            pay_id,
        ) = row
        prov_name = f"{p_first or ''} {p_last or ''}".strip() or p_user or "Provider"
        cust_name = f"{c_first or ''} {c_last or ''}".strip() or "Customer"
        domain = self.to_domain(
            b,
            customer_name=cust_name,
            customer_phone=c_phone,
            customer_email=c_email,
            provider_name=prov_name,
            provider_phone=p_phone,
            provider_email=p_email,
            service_title=srv_name,
            company_name=(co_company_name or co_name) or None,
            payment_id=str(pay_id) if pay_id is not None else None,
        )
        domain.provider_user_id = p_user_id
        domain.customer_user_id = c_user_id
        return domain

    async def update_status(
        self,
        booking_id: UUID,
        status: str,
        admin_commission: float | None = None,
    ) -> BookedService | None:
        values: dict[str, Any] = {"status": status}
        if admin_commission is not None:
            values["admin_commission"] = Decimal(str(admin_commission))

        stmt = (
            update(self.model)
            .where(self.model.id == booking_id)
            .values(**values)
            .returning(self.model)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def update_note(
        self,
        booking_id: UUID,
        admin_note: str | None,
    ) -> BookedService | None:
        stmt = (
            update(self.model)
            .where(self.model.id == booking_id)
            .values(admin_note=admin_note)
            .returning(self.model)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def update_fields(
        self,
        booking_id: UUID,
        values: dict[str, Any],
    ) -> BookedService | None:
        stmt = (
            update(self.model)
            .where(self.model.id == booking_id)
            .values(**values)
            .returning(self.model)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    def _document_to_domain(entity: BookedServiceDocument) -> BookingDocumentDomain:
        return BookingDocumentDomain(
            id=entity.id,
            booking_id=entity.booking_id,
            doc_type=entity.doc_type,
            storage_url=entity.storage_url,
            file_name=entity.file_name,
            uploaded_at=entity.uploaded_at,
        )

    async def list_documents(self, booking_id: UUID) -> list[BookingDocumentDomain]:
        stmt = (
            select(BookedServiceDocument)
            .where(BookedServiceDocument.booking_id == booking_id)
            .order_by(BookedServiceDocument.uploaded_at.asc())
        )
        res = await self.session.execute(stmt)
        return [self._document_to_domain(e) for e in res.scalars().all()]

    async def upsert_document(
        self,
        booking_id: UUID,
        doc_type: str,
        storage_url: str,
        file_name: str | None,
    ) -> BookingDocumentDomain:
        now = datetime.now(timezone.utc)
        existing = (
            await self.session.execute(
                select(BookedServiceDocument).where(
                    BookedServiceDocument.booking_id == booking_id,
                    BookedServiceDocument.doc_type == doc_type,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.storage_url = storage_url
            existing.file_name = file_name
            existing.uploaded_at = now
            await self.session.flush()
            return self._document_to_domain(existing)
        entity = BookedServiceDocument(
            id=uuid4(),
            booking_id=booking_id,
            doc_type=doc_type,
            storage_url=storage_url,
            file_name=file_name,
            uploaded_at=now,
        )
        self.session.add(entity)
        await self.session.flush()
        return self._document_to_domain(entity)

    async def delete_document(self, booking_id: UUID, doc_id: UUID) -> bool:
        res = await self.session.execute(
            delete(BookedServiceDocument).where(
                BookedServiceDocument.id == doc_id,
                BookedServiceDocument.booking_id == booking_id,
            )
        )
        return bool(res.rowcount and res.rowcount > 0)

    async def delete_booking_cascade(self, booking_id: UUID) -> bool:
        # Cascade delete from Notification, Payment, BookedServiceDocument, BookedService
        await self.session.execute(
            delete(BookedServiceDocument).where(BookedServiceDocument.booking_id == booking_id)
        )
        await self.session.execute(
            delete(Notification).where(Notification.booking_id == booking_id)
        )
        await self.session.execute(
            delete(Payment).where(Payment.booking_id == booking_id)
        )
        del_b = await self.session.execute(
            delete(self.model).where(self.model.id == booking_id)
        )
        return bool(del_b.rowcount and del_b.rowcount > 0)

    async def apply_settlement(
        self,
        booking_id: UUID,
        *,
        job_total: float,
        platform_collected: float,
        commission_fee: float,
        payment_id: UUID | None = None,
        complete: bool = False,
    ) -> BookedService | None:
        values: dict[str, Any] = {
            "price": Decimal(str(job_total)),
            "sub_total": Decimal(str(job_total)),
            "total_amount": Decimal(str(platform_collected)),
            "admin_commission": Decimal(str(commission_fee)),
            "payment_status": "payment_completed",
            "payment_completed": True,
            "payment_type": "telebirr",
        }
        if complete:
            values["status"] = "completed"
        stmt = (
            update(self.model)
            .where(self.model.id == booking_id)
            .values(**values)
            .returning(self.model)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def mark_payment_completed(
        self,
        booking_id: UUID,
        payment_method: str = "chapa",
        tx_ref: str | None = None,
        provider: str | None = None,
    ) -> BookedService | None:
        from datetime import datetime, timezone
        from uuid import uuid4

        stmt = (
            update(self.model)
            .where(self.model.id == booking_id)
            .values(
                payment_completed=True,
                payment_status="payment_completed",
                payment_type=payment_method,
            )
            .returning(self.model)
        )
        res = await self.session.execute(stmt)
        booking = res.scalar_one_or_none()
        if not booking:
            return None

        now = datetime.now(timezone.utc)
        clean_ref = (tx_ref or "").strip() or None
        resolved_provider = provider or payment_method

        existing: Payment | None = None
        if clean_ref is not None:
            existing = (
                await self.session.execute(
                    select(Payment).where(Payment.provider_ref == clean_ref).limit(1)
                )
            ).scalar_one_or_none()

        if existing is None:
            existing = (
                await self.session.execute(
                    select(Payment)
                    .where(
                        Payment.booking_id == booking_id,
                        Payment.status == "pending_payment",
                    )
                    .order_by(Payment.created_at.desc().nullslast())
                    .limit(1)
                )
            ).scalar_one_or_none()

        if existing is not None:
            existing.status = "payment_completed"
            existing.payment_method = payment_method
            existing.provider = resolved_provider
            if clean_ref is not None:
                existing.provider_ref = clean_ref
            existing.updated_at = now
        elif booking.customer_id is not None:
            amt = booking.total_amount or booking.sub_total or booking.price or Decimal("0")
            self.session.add(
                Payment(
                    id=uuid4(),
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    amount=Decimal(str(amt)),
                    currency="ETB",
                    status="payment_completed",
                    payment_method=payment_method,
                    provider=resolved_provider,
                    provider_ref=clean_ref,
                    created_at=now,
                    updated_at=now,
                )
            )
        return booking

    async def get_wallet_ledger_for_booking(
        self, booking_id: UUID
    ) -> list[BookingWalletLedgerItemDomain]:
        stmt = (
            select(WalletTransaction)
            .where(WalletTransaction.transaction_id == str(booking_id))
            .order_by(WalletTransaction.created_date.asc())
        )
        res = await self.session.execute(stmt)
        rows = res.scalars().all()
        return [
            BookingWalletLedgerItemDomain(
                id=r.id,
                amount=r.amount,
                is_credit=r.is_credit,
                note=r.note,
                type=r.type,
                payment_type=r.payment_type,
                created_date=r.created_date,
            )
            for r in rows
        ]

    async def count_pending_badge(self) -> int:
        stmt = select(func.count(self.model.id)).where(
            self.model.is_archived.is_(False),
            self.model.status.in_(["pending", "pending_approval"]),
        )
        res = await self.session.execute(stmt)
        return int(res.scalar_one() or 0)

