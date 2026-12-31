"""Repository for ServiceOffer persistence, queries, and booking linkage."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from app.domain.offer import ServiceOfferDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.booking import ServiceOffer
from app.persistence.sqlalchemy.models.catalog import Service
from app.persistence.sqlalchemy.models.identity import Customer, Provider


class ServiceOfferRepository(BaseRepository[ServiceOffer, ServiceOfferDomain]):
    model = ServiceOffer

    @staticmethod
    def _coerce_uuid(value: str | UUID | None) -> UUID | None:
        if value is None or isinstance(value, UUID):
            return value
        try:
            return UUID(str(value).strip())
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _coerce_datetime(value: datetime | str | None) -> datetime | None:
        if value is None or isinstance(value, datetime):
            return value
        raw = str(value).strip()
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _join_name(first: str | None, last: str | None) -> str | None:
        full = f"{first or ''} {last or ''}".strip()
        return full or None

    def to_domain(
        self,
        entity: ServiceOffer,
        service_name: str | None = None,
        customer_name: str | None = None,
        provider_name: str | None = None,
    ) -> ServiceOfferDomain:
        return ServiceOfferDomain(
            id=entity.id,
            service_id=str(entity.service_id),
            customer_id=str(entity.customer_id),
            provider_id=str(entity.provider_id),
            offered_price=float(entity.offered_price),
            status=entity.status,
            message=entity.message,
            booking_id=str(entity.booking_id) if entity.booking_id else None,
            expires_at=entity.expires_at,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            booking_date=entity.booking_date,
            booking_address=entity.booking_address,
            service_description=entity.service_description,
            service_name=service_name,
            customer_name=customer_name,
            provider_name=provider_name,
        )

    def _enriched_query(self):
        return (
            select(
                ServiceOffer,
                Service.service_name,
                Customer.first_name,
                Customer.last_name,
                Provider.first_name,
                Provider.last_name,
            )
            .outerjoin(Service, ServiceOffer.service_id == Service.id)
            .outerjoin(Customer, ServiceOffer.customer_id == Customer.id)
            .outerjoin(Provider, ServiceOffer.provider_id == Provider.id)
        )

    def _row_to_domain(self, row: Any) -> ServiceOfferDomain:
        entity, s_name, c_first, c_last, p_first, p_last = row
        return self.to_domain(
            entity,
            service_name=s_name,
            customer_name=self._join_name(c_first, c_last),
            provider_name=self._join_name(p_first, p_last),
        )

    async def get_by_id_for_update(self, offer_id: UUID) -> ServiceOfferDomain | None:
        stmt = select(ServiceOffer).where(ServiceOffer.id == offer_id).with_for_update()
        res = await self.session.execute(stmt)
        entity = res.scalar_one_or_none()
        return self.to_domain(entity) if entity else None

    async def create_offer(self, data: dict[str, Any]) -> ServiceOfferDomain:
        offer_id = data.get("id") or uuid4()
        now = datetime.now(timezone.utc)
        entity = ServiceOffer(
            id=offer_id,
            service_id=UUID(str(data["service_id"])),
            customer_id=UUID(str(data["customer_id"])),
            provider_id=UUID(str(data["provider_id"])),
            offered_price=Decimal(str(data["offered_price"])),
            message=data.get("message"),
            status=data.get("status", "pending"),
            booking_id=self._coerce_uuid(data.get("booking_id")),
            expires_at=self._coerce_datetime(data.get("expires_at")),
            created_at=data.get("created_at") or now,
            updated_at=data.get("updated_at") or now,
            booking_date=self._coerce_datetime(data.get("booking_date")),
            booking_address=data.get("booking_address"),
            service_description=data.get("service_description"),
        )
        self.session.add(entity)
        await self.session.flush()
        await self.session.refresh(entity)
        return await self.get_by_id_enriched(entity.id) or self.to_domain(entity)

    async def get_by_id_enriched(self, offer_id: UUID) -> ServiceOfferDomain | None:
        stmt = self._enriched_query().where(ServiceOffer.id == offer_id)
        res = await self.session.execute(stmt)
        row = res.first()
        return self._row_to_domain(row) if row else None

    async def get_by_booking_id(self, booking_id: str | UUID) -> ServiceOfferDomain | None:
        booking_uuid = self._coerce_uuid(booking_id)
        if booking_uuid is None:
            return None
        stmt = (
            self._enriched_query()
            .where(ServiceOffer.booking_id == booking_uuid)
            .order_by(ServiceOffer.created_at.asc())
            .limit(1)
        )
        res = await self.session.execute(stmt)
        row = res.first()
        return self._row_to_domain(row) if row else None

    async def has_pending_offer(
        self, service_id: str | UUID, customer_id: str | UUID, provider_id: str | UUID
    ) -> bool:
        s_uuid = self._coerce_uuid(service_id)
        c_uuid = self._coerce_uuid(customer_id)
        p_uuid = self._coerce_uuid(provider_id)
        if s_uuid is None or c_uuid is None or p_uuid is None:
            return False
        stmt = select(func.count(ServiceOffer.id)).where(
            ServiceOffer.service_id == s_uuid,
            ServiceOffer.customer_id == c_uuid,
            ServiceOffer.provider_id == p_uuid,
            ServiceOffer.status == "pending",
        )
        res = await self.session.execute(stmt)
        cnt = res.scalar_one() or 0
        return cnt > 0

    async def list_for_customer(
        self, customer_id: str | UUID, limit: int = 50, offset: int = 0
    ) -> list[ServiceOfferDomain]:
        c_uuid = self._coerce_uuid(customer_id)
        if c_uuid is None:
            return []
        stmt = (
            self._enriched_query()
            .where(ServiceOffer.customer_id == c_uuid)
            .order_by(ServiceOffer.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.session.execute(stmt)
        return [self._row_to_domain(row) for row in res.all()]

    async def list_for_provider(
        self, provider_id: str | UUID, limit: int = 50, offset: int = 0
    ) -> list[ServiceOfferDomain]:
        p_uuid = self._coerce_uuid(provider_id)
        if p_uuid is None:
            return []
        stmt = (
            self._enriched_query()
            .where(ServiceOffer.provider_id == p_uuid)
            .order_by(ServiceOffer.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.session.execute(stmt)
        return [self._row_to_domain(row) for row in res.all()]

    async def update_status(self, offer_id: UUID, status: str) -> ServiceOfferDomain | None:
        now = datetime.now(timezone.utc)
        stmt = (
            update(ServiceOffer)
            .where(ServiceOffer.id == offer_id)
            .values(status=status, updated_at=now)
            .returning(ServiceOffer)
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        entity = res.scalar_one_or_none()
        if not entity:
            return None
        return await self.get_by_id_enriched(entity.id) or self.to_domain(entity)

    async def attach_booking(self, offer_id: UUID, booking_id: str | UUID) -> ServiceOfferDomain | None:
        booking_uuid = self._coerce_uuid(booking_id)
        if booking_uuid is None:
            return None
        now = datetime.now(timezone.utc)
        stmt = (
            update(ServiceOffer)
            .where(ServiceOffer.id == offer_id)
            .values(booking_id=booking_uuid, updated_at=now)
            .returning(ServiceOffer)
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        entity = res.scalar_one_or_none()
        if not entity:
            return None
        return await self.get_by_id_enriched(entity.id) or self.to_domain(entity)
