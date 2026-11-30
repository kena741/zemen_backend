"""Admin ops-alert SMS endpoint."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.config import settings
from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.sms.provider import get_sms_provider

router = APIRouter(prefix="/admin", tags=["admin-ops"])

CanWriteNotifications = Annotated[
    AdminContext, Depends(require_admin_permission("notifications:write"))
]


class OpsAlertRequest(BaseModel):
    title: str | None = None
    body: str | None = None
    count: int | None = None
    message: str | None = None


def _format_ops_alert(title: str, body: str | None, count: int | None) -> str:
    clean_title = title.strip() or "Ops alert"
    clean_body = (body or "").strip()
    if count and count > 1:
        suffix = f" — {clean_body}" if clean_body else ""
        return f"Zemen Ops: {count} items need attention. First: {clean_title}{suffix}"
    if clean_body:
        return f"Zemen Ops: {clean_title} — {clean_body}"
    return f"Zemen Ops: {clean_title}"


@router.post(
    "/ops-alert",
    operation_id="admin_ops_alert",
    summary="Send ops attention SMS (optional, env-gated)",
)
async def ops_alert(
    body: OpsAlertRequest,
    _: CanWriteNotifications,
) -> dict[str, Any]:
    message = (body.message or "").strip() or _format_ops_alert(
        title=body.title or "Ops alert",
        body=body.body,
        count=body.count,
    )
    trimmed = " ".join(message.split()).strip()[:400]
    if not trimmed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="message is empty")

    if not settings.OPS_ALERT_SMS_ENABLED:
        return {"ok": True, "skipped": "disabled"}

    recipient = (settings.OPS_ALERT_SMS_TO or "").strip()
    if not recipient:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="OPS_ALERT_SMS_TO is empty")

    sent = await get_sms_provider().send_sms(recipient, trimmed)
    if not sent:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to send ops SMS")
    return {"ok": True}
