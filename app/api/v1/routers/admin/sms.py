"""Admin SMS send wrapper."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services.admin.audit_service import AdminAuditService
from app.core.sms.provider import get_sms_provider
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-sms"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanWriteNotifications = Annotated[
    AdminContext, Depends(require_admin_permission("notifications:write"))
]


class AdminSmsSendRequest(BaseModel):
    recipient: str
    message: str
    callback: str | None = None


@router.post(
    "/sms/send",
    operation_id="admin_sms_send",
    summary="Send a plain SMS via the configured gateway",
)
async def admin_sms_send(
    body: AdminSmsSendRequest,
    ctx: CanWriteNotifications,
    db: Db,
) -> dict[str, Any]:
    recipient = body.recipient.strip()
    message = body.message.strip()
    if not recipient or not message:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="recipient and message are required",
        )

    sent = await get_sms_provider().send_sms(recipient, message)
    if not sent:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="SMS send failed")

    await AdminAuditService(ActivityLogRepository(db)).log_action(
        action="send",
        resource_type="sms",
        resource_id=None,
        summary=f"Sent SMS to {recipient}",
        ctx=ctx,
        metadata={
            "recipient": recipient,
            "message_length": len(message),
            "message_preview": message[:120] + ("…" if len(message) > 120 else ""),
        },
    )
    return {"success": True}
