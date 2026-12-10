"""Repository for customer-saved service drafts (`customers_service` + `customer_service_details`)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.catalog import CustomerServiceDetail, CustomersService


class SavedServicesRepository:
    """Data-access layer for `customers_service` containers and `customer_service_details` drafts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_container(self, customer_id: UUID) -> CustomersService | None:
        stmt = (
            select(CustomersService)
            .where(CustomersService.customer_id == customer_id)
            .order_by(CustomersService.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def ensure_container(self, customer_id: UUID) -> CustomersService:
        row = await self.get_container(customer_id)
        if row is not None:
            return row
        row = CustomersService(id=uuid4(), customer_id=customer_id, created_at=datetime.now(UTC))
        self.session.add(row)
        await self.session.flush()
        return row

    async def list_details(self, customer_service_id: UUID) -> list[CustomerServiceDetail]:
        stmt = (
            select(CustomerServiceDetail)
            .where(CustomerServiceDetail.customer_service_id == customer_service_id)
            .order_by(CustomerServiceDetail.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def replace_details(
        self, customer_service_id: UUID, payloads: list[dict[str, Any]]
    ) -> list[CustomerServiceDetail]:
        existing = {
            row.id: row
            for row in (
                await self.session.execute(
                    select(CustomerServiceDetail).where(
                        CustomerServiceDetail.customer_service_id == customer_service_id
                    )
                )
            ).scalars()
        }
        out: list[CustomerServiceDetail] = []
        keep: set[UUID] = set()
        for payload in payloads:
            rid = payload["id"]
            if isinstance(rid, str):
                rid = UUID(rid)
                payload["id"] = rid
            row = existing.get(rid)
            if row is None:
                row = CustomerServiceDetail(**payload)
                self.session.add(row)
            else:
                for key, value in payload.items():
                    if key != "id":
                        setattr(row, key, value)
            keep.add(row.id)
            out.append(row)
        for rid, row in existing.items():
            if rid not in keep:
                await self.session.delete(row)
        await self.session.flush()
        return out

    async def delete_detail(self, customer_service_id: UUID, detail_id: UUID) -> bool:
        row = (
            await self.session.execute(
                select(CustomerServiceDetail).where(
                    CustomerServiceDetail.id == detail_id,
                    CustomerServiceDetail.customer_service_id == customer_service_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return False
        await self.session.delete(row)
        await self.session.flush()
        return True
