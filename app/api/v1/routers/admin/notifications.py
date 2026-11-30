"""Admin inbox notifications — remount of archived admin_catalog routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.admin_catalog import NotificationBulkResult, NotificationIdsBody
from app.api.v1.schemas.notification import NotificationOut
from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services import admin_catalog
from app.persistence.sqlalchemy.deps import get_db
from app.persistence.sqlalchemy.models import Notification

router = APIRouter(prefix="/admin", tags=["admin-notifications"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadNotifications = Annotated[
    AdminContext, Depends(require_admin_permission("notifications:read"))
]
CanWriteNotifications = Annotated[
    AdminContext, Depends(require_admin_permission("notifications:write"))
]


@router.get(
    "/notifications",
    response_model=list[NotificationOut],
    operation_id="admin_list_notifications",
    summary="List admin-inbox notifications",
)
async def admin_list_notifications(
    _: CanReadNotifications,
    db: Db,
    limit: int = Query(100, ge=1, le=500),
    unread_only: bool = Query(False, alias="unreadOnly"),
) -> list[NotificationOut]:
    stmt = select(Notification).where(Notification.recipient_role == "admin")
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    stmt = stmt.order_by(Notification.created_at.desc().nulls_last()).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [NotificationOut.model_validate(r) for r in rows]


@router.post(
    "/notifications/read",
    response_model=NotificationBulkResult,
    operation_id="admin_mark_notifications_read",
    summary="Mark admin notifications read",
)
async def admin_mark_notifications_read(
    body: NotificationIdsBody,
    ctx: CanWriteNotifications,
    db: Db,
) -> NotificationBulkResult:
    ids, read_at = await admin_catalog.mark_notifications_read(db, ctx, body.ids)
    return NotificationBulkResult(ids=ids, read_at=read_at)


@router.post(
    "/notifications/delete",
    response_model=NotificationBulkResult,
    operation_id="admin_delete_notifications",
    summary="Delete admin notifications by id",
)
async def admin_delete_notifications(
    body: NotificationIdsBody,
    ctx: CanWriteNotifications,
    db: Db,
) -> NotificationBulkResult:
    if not body.ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="ids is required",
        )
    return NotificationBulkResult(ids=await admin_catalog.delete_notifications(db, ctx, body.ids))
