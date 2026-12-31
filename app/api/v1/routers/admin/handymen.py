"""Admin handymen CRUD — remount of archived admin_catalog handymen routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.admin_catalog import AdminHandymanCreate, AdminHandymanOut, AdminHandymanPatch
from app.api.v1.schemas.common import Page, PageMeta
from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services import admin_catalog
from app.core.services.admin_catalog import AdminConflict
from app.persistence.sqlalchemy.deps import get_db
from app.persistence.sqlalchemy.models import Handyman

router = APIRouter(prefix="/admin", tags=["admin-handymen"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadProviders = Annotated[AdminContext, Depends(require_admin_permission("providers:read"))]
CanWriteProviders = Annotated[AdminContext, Depends(require_admin_permission("providers:write"))]


def _conflict(exc: AdminConflict) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))


async def _get_or_404(db: AsyncSession, handyman_id: UUID) -> Handyman:
    row = (
        await db.execute(select(Handyman).where(Handyman.id == handyman_id).with_for_update())
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Handyman not found")
    return row


@router.get(
    "/handymen",
    response_model=Page[AdminHandymanOut],
    operation_id="admin_list_handymen",
    summary="List handymen",
)
async def admin_list_handymen(
    _: CanReadProviders,
    db: Db,
    provider_id: UUID | None = Query(None, alias="providerId"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Page[AdminHandymanOut]:
    stmt = select(Handyman)
    if provider_id is not None:
        stmt = stmt.where(Handyman.provider_id == provider_id)
    stmt = stmt.order_by(Handyman.created_at.desc().nulls_last()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).scalars().all()
    return Page(
        items=[AdminHandymanOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "/handymen",
    response_model=AdminHandymanOut,
    status_code=201,
    operation_id="admin_create_handyman",
    summary="Create handyman",
)
async def admin_create_handyman(
    body: AdminHandymanCreate,
    ctx: CanWriteProviders,
    db: Db,
) -> AdminHandymanOut:
    try:
        row = await admin_catalog.create_handyman(db, ctx, body.model_dump())
    except AdminConflict as exc:
        raise _conflict(exc) from exc
    return AdminHandymanOut.model_validate(row)


@router.patch(
    "/handymen/{handyman_id}",
    response_model=AdminHandymanOut,
    operation_id="admin_update_handyman",
    summary="Update handyman",
)
async def admin_update_handyman(
    handyman_id: UUID,
    body: AdminHandymanPatch,
    ctx: CanWriteProviders,
    db: Db,
) -> AdminHandymanOut:
    row = await _get_or_404(db, handyman_id)
    try:
        row = await admin_catalog.update_handyman(db, ctx, row, body.model_dump(exclude_unset=True))
    except AdminConflict as exc:
        raise _conflict(exc) from exc
    return AdminHandymanOut.model_validate(row)


@router.delete(
    "/handymen/{handyman_id}",
    status_code=204,
    operation_id="admin_delete_handyman",
    summary="Delete handyman",
)
async def admin_delete_handyman(
    handyman_id: UUID,
    ctx: CanWriteProviders,
    db: Db,
) -> Response:
    row = await _get_or_404(db, handyman_id)
    try:
        await admin_catalog.delete_handyman(db, ctx, row)
    except AdminConflict as exc:
        raise _conflict(exc) from exc
    return Response(status_code=204)
