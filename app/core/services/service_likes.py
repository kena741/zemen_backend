"""Atomic like/unlike via normalized `service_likes` table."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models import Service, ServiceLike


async def set_like(db: AsyncSession, service_id: UUID, user_id: UUID, *, liked: bool) -> Service | None:
    row = (await db.execute(select(Service).where(Service.id == service_id))).scalar_one_or_none()
    if row is None:
        return None
    if liked:
        stmt = (
            pg_insert(ServiceLike)
            .values(service_id=service_id, user_id=user_id, created_at=datetime.now(timezone.utc))
            .on_conflict_do_nothing(index_elements=["service_id", "user_id"])
        )
        await db.execute(stmt)
    else:
        await db.execute(
            delete(ServiceLike).where(
                ServiceLike.service_id == service_id,
                ServiceLike.user_id == user_id,
            )
        )
    await db.flush()
    return row
