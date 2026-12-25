"""Mobile-specific repository for BookedService queries, upserts (setOrder), and lifecycle actions."""

from __future__ import annotations

import calendar
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, extract, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.booking import BookingDomain, MonthlyEarningsDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.booking import BookedService, ServiceOffer
from app.persistence.sqlalchemy.models.finance import Payment, WalletTransaction
from app.persistence.sqlalchemy.models.identity import Customer, Handyman, Provider


class MobileBookingRepository(BaseRepository[BookedService, BookingDomain]):
    model = BookedService

    def to_domain(
        self,
        entity: BookedService,
        customer_name: str | None = None,
        provider_name: str | None = None,
        handyman_name: str | None = None,
        customer: Customer | None = None,
        provider: Provider | None = None,
    ) -> BookingDomain:
        first_name = customer.first_name if customer else ""
        last_name = customer.last_name if customer else ""
        cust_name = (
            customer_name
            or f"{first_name} {last_name}".strip()
            or "Customer"
        )
        return BookingDomain(
            id=entity.id,
            provider_id=entity.provider_id,
            customer_id=entity.customer_id,
            service_id=entity.service_id,
            handyman_id=entity.handyman_id,
            payment_id=None,
            provider_user_id=provider.user_id if provider else None,
            customer_user_id=customer.user_id if customer else None,
            service_name=entity.service_name,
            first_name=first_name,
            last_name=last_name,
            email=customer.email if customer else None,
            phone_number=customer.phone if customer else "",
            price=float(entity.price) if entity.price is not None else None,
            discount=entity.discount,
            total_amount=float(entity.total_amount) if entity.total_amount is not None else None,
            sub_total=float(entity.sub_total) if entity.sub_total is not None else None,
            tax_list=entity.tax_list or [],
            quantity=entity.quantity,
            booking_date=entity.booking_date,
            payment_completed=entity.payment_completed,
            payment_status=entity.payment_status,
            payment_type=entity.payment_type,
            status=entity.status,
            reason=entity.reason,
            country_code=customer.country_code if customer else None,
            is_archived=entity.is_archived,
            pre_payment_extra_charge_payment=entity.pre_payment_extra_charge_payment,
            post_job_payment=entity.post_job_payment,
            provider_myself=entity.provider_myself,
            description=entity.description,
            service_image=entity.service_image,
            booking_address=entity.booking_address,
            service_details=entity.service_details,
            service_proof=entity.service_proof,
            service_proof_updated_at=entity.service_proof_updated_at,
            otp=entity.otp,
            start_time=entity.start_time,
            end_time=entity.end_time,
            hold_time=entity.hold_time,
            extra_charge_amount=entity.extra_charge_amount,
            extra_charge_gst=entity.extra_charge_gst,
            extra_charge_model=entity.extra_charge_model,
            post_job=entity.post_job,
            coupon=entity.coupon,
            current_period_start=entity.current_period_start,
            current_period_end=entity.current_period_end,
            next_cycle_due=entity.next_cycle_due,
            next_cycle_notified_at=entity.next_cycle_notified_at,
            created_at=entity.created_at,
            customer_name=cust_name,
            provider_name=provider_name,
            handyman_name=handyman_name,
        )

    async def get_booking_entity(self, booking_id: UUID) -> BookedService | None:
        """Fetch raw BookedService ORM row for transactional payment updates."""
        stmt = select(BookedService).where(BookedService.id == booking_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def flush_changes(self) -> None:
        """Flush pending booking changes within the current transaction."""
        await self.session.flush()

    async def get_by_id_enriched(self, booking_id: UUID) -> BookingDomain | None:
        stmt = (
            select(
                BookedService,
                Customer,
                Provider,
                func.concat(Handyman.first_name, " ", Handyman.last_name).label("hm_name"),
            )
            .outerjoin(Customer, BookedService.customer_id == Customer.id)
            .outerjoin(Provider, BookedService.provider_id == Provider.id)
            .outerjoin(Handyman, BookedService.handyman_id == Handyman.id)
            .where(BookedService.id == booking_id)
        )
        res = await self.session.execute(stmt)
        row = res.first()
        if not row:
            return None
        entity, customer, provider, hm_name = row
        cust_name = f"{customer.first_name} {customer.last_name}".strip() if customer else None
        prov_name = (
            f"{provider.first_name or ''} {provider.last_name or ''}".strip() or provider.user_name
            if provider
            else None
        )
        return self.to_domain(
            entity,
            customer_name=cust_name,
            provider_name=prov_name,
            handyman_name=hm_name.strip() if hm_name else None,
            customer=customer,
            provider=provider,
        )

    async def upsert_booking(
        self, payload: dict[str, Any], *, commit: bool = True
    ) -> BookingDomain:
        booking_id = payload.get("id")
        if not booking_id:
            booking_id = uuid4()
        elif isinstance(booking_id, str):
            booking_id = UUID(booking_id)

        stmt = select(BookedService).where(BookedService.id == booking_id)
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()

        def _to_uuid(val: Any) -> UUID | None:
            if not val:
                return None
            return val if isinstance(val, UUID) else UUID(str(val))

        def _to_decimal(val: Any) -> Decimal | None:
            if val is None or val == "":
                return None
            return Decimal(str(val))

        def _to_dt(val: Any) -> datetime | None:
            if not val:
                return None
            if isinstance(val, datetime):
                return val
            if isinstance(val, str):
                return datetime.fromisoformat(val.replace("Z", "+00:00"))
            return None

        if entity is None:
            now = datetime.now(timezone.utc)
            entity = BookedService(
                id=booking_id,
                provider_id=_to_uuid(payload["provider_id"]),
                customer_id=_to_uuid(payload.get("customer_id")),
                service_id=_to_uuid(payload.get("service_id")),
                handyman_id=_to_uuid(payload.get("handyman_id")),
                service_name=payload.get("service_name"),
                price=_to_decimal(payload.get("price")),
                discount=str(payload.get("discount")) if payload.get("discount") is not None else None,
                total_amount=_to_decimal(payload.get("total_amount")),
                sub_total=_to_decimal(payload.get("sub_total")),
                tax_list=payload.get("tax_list", []),
                quantity=int(payload.get("quantity", 1)),
                booking_date=_to_dt(payload.get("booking_date")) or now,
                payment_completed=bool(payload.get("payment_completed", False)),
                pre_payment_extra_charge_payment=bool(payload.get("pre_payment_extra_charge_payment", False)),
                post_job_payment=bool(payload.get("post_job_payment", False)),
                provider_myself=bool(payload.get("provider_myself", False)),
                description=payload.get("description"),
                service_image=payload.get("service_image"),
                created_at=_to_dt(payload.get("created_at")) or now,
                booking_address=payload.get("booking_address"),
                service_details=payload.get("service_details"),
                payment_type=payload.get("payment_type"),
                payment_status=payload.get("payment_status", "pending_payment"),
                status=payload.get("status", "pending"),
                reason=payload.get("reason"),
                is_archived=bool(payload.get("is_archived", False)),
                current_period_start=_to_dt(payload.get("current_period_start")),
                current_period_end=_to_dt(payload.get("current_period_end")),
                next_cycle_due=bool(payload.get("next_cycle_due", False)),
                service_proof=payload.get("service_proof"),
                service_proof_updated_at=_to_dt(payload.get("service_proof_updated_at")),
                otp=payload.get("otp"),
                start_time=_to_dt(payload.get("start_time")),
                end_time=_to_dt(payload.get("end_time")),
                hold_time=payload.get("hold_time"),
                extra_charge_amount=payload.get("extra_charge_amount"),
                extra_charge_gst=payload.get("extra_charge_gst"),
                extra_charge_model=payload.get("extra_charge_model"),
                post_job=payload.get("post_job"),
                coupon=payload.get("coupon"),
            )
            self.session.add(entity)
        else:
            # Update fields present in payload
            for key, val in payload.items():
                if hasattr(entity, key):
                    if key in {"id"}:
                        continue
                    if key.endswith("_id") or key.endswith("_user_id"):
                        setattr(entity, key, _to_uuid(val))
                    elif key in {"price", "total_amount", "sub_total", "admin_commission"}:
                        setattr(entity, key, _to_decimal(val))
                    elif key in {"booking_date", "created_at", "start_time", "end_time", "current_period_start", "current_period_end", "service_proof_updated_at", "next_cycle_notified_at"}:
                        setattr(entity, key, _to_dt(val))
                    else:
                        setattr(entity, key, val)

        if commit:
            await self.session.commit()
        else:
            await self.session.flush()
        return await self.get_by_id_enriched(entity.id) or self.to_domain(entity)

    async def list_for_customer(
        self,
        customer_id: UUID,
        status: str | None = None,
        is_upcoming: bool = False,
        is_completed: bool = False,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BookingDomain]:
        stmt = (
            select(BookedService, Customer, Provider)
            .outerjoin(Customer, BookedService.customer_id == Customer.id)
            .outerjoin(Provider, BookedService.provider_id == Provider.id)
            .where(BookedService.customer_id == customer_id)
        )
        if not include_archived:
            stmt = stmt.where(BookedService.is_archived.is_(False))
        if is_upcoming:
            stmt = stmt.where(BookedService.status.in_(["pending", "accepted", "on_going", "hold"]))
        elif is_completed:
            stmt = stmt.where(BookedService.status == "completed")
        elif status:
            stmt = stmt.where(BookedService.status == status)

        stmt = stmt.order_by(BookedService.created_at.desc()).limit(limit).offset(offset)
        res = await self.session.execute(stmt)
        return [
            self.to_domain(e, customer=c, provider=p)
            for e, c, p in res.all()
        ]

    async def list_for_provider(
        self,
        provider_id: UUID,
        status: str | None = None,
        is_upcoming: bool = False,
        is_completed: bool = False,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[BookingDomain]:
        stmt = (
            select(BookedService, Customer, Provider)
            .outerjoin(Customer, BookedService.customer_id == Customer.id)
            .outerjoin(Provider, BookedService.provider_id == Provider.id)
            .where(BookedService.provider_id == provider_id)
        )
        if not include_archived:
            stmt = stmt.where(BookedService.is_archived.is_(False))

        if is_upcoming:
            # Upcoming bookings: status pending, accepted, on_going, hold
            stmt = stmt.where(BookedService.status.in_(["pending", "accepted", "on_going", "hold"]))
        elif is_completed:
            stmt = stmt.where(BookedService.status == "completed")
        elif status:
            stmt = stmt.where(BookedService.status == status)

        stmt = stmt.order_by(BookedService.booking_date.asc(), BookedService.created_at.desc()).limit(limit).offset(offset)
        res = await self.session.execute(stmt)
        return [
            self.to_domain(e, customer=c, provider=p)
            for e, c, p in res.all()
        ]

    async def delete_unpaid_pending(self, booking_id: UUID, customer_id: UUID) -> bool:
        stmt = (
            delete(BookedService)
            .where(
                BookedService.id == booking_id,
                BookedService.customer_id == customer_id,
                BookedService.payment_completed.is_(False),
                BookedService.status == "pending",
            )
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return bool(res.rowcount and res.rowcount > 0)

    async def cancel_pending_offers(
        self,
        booking_id: UUID,
        customer_id: UUID | None = None,
        service_id: UUID | None = None,
    ) -> int:
        pending = (
            await self.session.execute(
                select(ServiceOffer).where(
                    ServiceOffer.booking_id == booking_id,
                    ServiceOffer.status == "pending",
                )
            )
        ).scalars().all()
        if not pending and customer_id is not None and service_id is not None:
            pending = (
                await self.session.execute(
                    select(ServiceOffer).where(
                        ServiceOffer.customer_id == customer_id,
                        ServiceOffer.service_id == service_id,
                        ServiceOffer.status == "pending",
                    )
                )
            ).scalars().all()
        if not pending:
            return 0
        now = datetime.now(timezone.utc)
        for offer in pending:
            offer.status = "cancelled"
            offer.updated_at = now
        await self.session.commit()
        return len(pending)

    async def update_booking_fields(self, booking_id: UUID, fields: dict[str, Any]) -> BookingDomain | None:
        stmt = select(BookedService).where(BookedService.id == booking_id)
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        if not entity:
            return None

        for k, v in fields.items():
            if hasattr(entity, k):
                setattr(entity, k, v)

        await self.session.commit()
        return await self.get_by_id_enriched(entity.id) or self.to_domain(entity)

    async def get_monthly_earnings(
        self,
        provider_id: UUID,
        year: int | None = None,
        include_archived: bool = False,
    ) -> list[MonthlyEarningsDomain]:
        target_year = year or datetime.now(timezone.utc).year
        conditions = [
            BookedService.provider_id == provider_id,
            BookedService.status == "completed",
            extract("year", BookedService.booking_date) == target_year,
        ]
        if not include_archived:
            conditions.append(BookedService.is_archived.is_(False))
        stmt = (
            select(
                extract("month", BookedService.booking_date).label("month"),
                func.sum(BookedService.total_amount).label("total"),
                func.count(BookedService.id).label("count"),
            )
            .where(*conditions)
            .group_by(extract("month", BookedService.booking_date))
            .order_by(extract("month", BookedService.booking_date).asc())
        )
        res = await self.session.execute(stmt)
        out: list[MonthlyEarningsDomain] = []
        for row in res.all():
            m_int = int(row.month)
            out.append(
                MonthlyEarningsDomain(
                    year=target_year,
                    month=m_int,
                    month_name=calendar.month_name[m_int],
                    total_earnings=float(row.total or 0.0),
                    completed_bookings_count=int(row.count or 0),
                )
            )
        return out

    async def get_escrow_amount(self, booking_id: UUID) -> Decimal | None:
        stmt = select(func.coalesce(func.sum(Payment.amount), Decimal("0"))).where(
            Payment.booking_id == booking_id,
            Payment.status == "payment_completed",
        )
        res = await self.session.execute(stmt)
        total = res.scalar_one_or_none()
        if total is None or Decimal(str(total)) <= 0:
            return None
        return Decimal(str(total))

    async def has_refund_transaction(self, booking_id: UUID) -> bool:
        stmt = select(func.count(WalletTransaction.id)).where(
            WalletTransaction.transaction_id == str(booking_id),
            WalletTransaction.type == "customer",
            WalletTransaction.is_credit.is_(True),
        )
        res = await self.session.execute(stmt)
        cnt = res.scalar_one() or 0
        return cnt > 0

    async def credit_customer_wallet_refund(
        self,
        customer_id: UUID,
        customer_user_id: UUID | None,
        booking_id: UUID,
        amount: Decimal,
        note: str,
    ) -> None:
        now = datetime.now(timezone.utc)
        # 1. Lock customer row and credit wallet amount
        c_stmt = select(Customer).where(Customer.id == customer_id).with_for_update()
        c_res = await self.session.execute(c_stmt)
        customer = c_res.scalar_one_or_none()
        if customer:
            curr = customer.wallet_amount or Decimal("0.0")
            customer.wallet_amount = curr + amount

        # 2. Add WalletTransaction
        tx = WalletTransaction(
            id=uuid4(),
            customer_id=customer_id,
            user_id=customer_user_id or (customer.user_id if customer else None),
            amount=amount.quantize(Decimal("0.01")),
            is_credit=True,
            type="customer",
            payment_type="wallet",
            transaction_id=str(booking_id),
            note=note,
            created_date=now,
        )
        self.session.add(tx)

        # 3. Transition completed Payment rows and booking payment_status to payment_cancelled
        await self.session.execute(
            update(Payment)
            .where(Payment.booking_id == booking_id, Payment.status == "payment_completed")
            .values(status="payment_cancelled", updated_at=now)
        )
        await self.session.execute(
            update(BookedService)
            .where(BookedService.id == booking_id)
            .values(payment_status="payment_cancelled", payment_completed=False)
        )
        await self.session.commit()

    async def upsert_payment_record(
        self,
        booking_id: UUID,
        customer_id: UUID,
        amount: Decimal,
        status: str = "payment_completed",
        payment_method: str = "chapa",
        provider_ref: str | None = None,
        provider: str | None = None,
    ) -> None:
        stmt = (
            select(Payment)
            .where(Payment.booking_id == booking_id)
            .order_by(Payment.created_at.desc().nullslast())
            .limit(1)
        )
        res = await self.session.execute(stmt)
        existing = res.scalar_one_or_none()
        now = datetime.now(timezone.utc)
        resolved_provider = provider or payment_method
        if existing:
            existing.amount = amount
            existing.status = status
            existing.payment_method = payment_method
            existing.provider = resolved_provider
            existing.provider_ref = provider_ref
            existing.updated_at = now
        else:
            pay = Payment(
                id=uuid4(),
                booking_id=booking_id,
                customer_id=customer_id,
                amount=amount,
                currency="ETB",
                status=status,
                payment_method=payment_method,
                provider=resolved_provider,
                provider_ref=provider_ref,
                created_at=now,
                updated_at=now,
            )
            self.session.add(pay)
        await self.session.commit()

