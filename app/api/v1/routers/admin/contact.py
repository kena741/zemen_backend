"""Admin contact-messages API."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.contact_service import ContactAdminService
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-contact"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadContact = Annotated[AdminContext, Depends(require_admin_permission("contact:read"))]
CanWriteContact = Annotated[AdminContext, Depends(require_admin_permission("contact:write"))]


class ContactMessagePatch(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    subject: str | None = None
    message: str | None = None
    first_name: str | None = Field(default=None, alias="firstName")
    last_name: str | None = Field(default=None, alias="lastName")
    email: str | None = None
    phone: str | None = None


def _service(db: AsyncSession) -> ContactAdminService:
    return ContactAdminService(db, AdminAuditService(ActivityLogRepository(db)))


@router.get(
    "/contact-messages",
    operation_id="admin_contact_messages_list",
    summary="List contact form submissions",
)
async def list_contact_messages(
    _: CanReadContact,
    db: Db,
    q: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    data = await _service(db).list_messages(q=q, limit=limit)
    return {"data": data}


@router.get(
    "/contact-messages/{message_id}",
    operation_id="admin_contact_messages_get",
    summary="Get one contact message",
)
async def get_contact_message(
    message_id: UUID,
    _: CanReadContact,
    db: Db,
) -> dict[str, Any]:
    return {"data": await _service(db).get_message(message_id)}


@router.patch(
    "/contact-messages/{message_id}",
    operation_id="admin_contact_messages_patch",
    summary="Update contact message fields",
)
async def patch_contact_message(
    message_id: UUID,
    body: ContactMessagePatch,
    ctx: CanWriteContact,
    db: Db,
) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True, by_alias=False)
    data = await _service(db).patch_message(message_id, patch, ctx=ctx)
    return {"data": data}
