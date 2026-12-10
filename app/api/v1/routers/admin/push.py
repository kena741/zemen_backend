"""Admin broadcast push notify (+ optional SMS)."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.customer_service import CustomerAdminService
from app.core.services.admin.provider_service import ProviderAdminService
from app.core.sms.provider import get_sms_provider
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.provider_bank_repo import ProviderBankRepository
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-push"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanWritePush = Annotated[AdminContext, Depends(require_admin_permission("notifications:write"))]


class AdminPushNotifyRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    audience: Literal["provider", "customer"] | None = None
    provider_id: UUID | None = Field(default=None, alias="providerId")
    customer_id: UUID | None = Field(default=None, alias="customerId")
    title: str | None = None
    body: str | None = None
    route: str | None = None
    channel: str | None = None
    event: str | None = None
    amount: float | None = None
    rejection_reason: str | None = Field(default=None, alias="rejectionReason")
    provider_name: str | None = Field(default=None, alias="providerName")
    document_name: str | None = Field(default=None, alias="documentName")


class AdminBroadcastRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    title: str
    body: str
    route: str | None = None
    channel: Literal["push", "sms", "both"] = "push"
    active_only: bool = Field(default=True, alias="activeOnly")


def _customer_service(db: AsyncSession) -> CustomerAdminService:
    audit = AdminAuditService(ActivityLogRepository(db))
    return CustomerAdminService(
        customer_repo=CustomerRepository(db),
        provider_repo=ProviderRepository(db),
        audit_service=audit,
    )


def _provider_service(db: AsyncSession) -> ProviderAdminService:
    audit = AdminAuditService(ActivityLogRepository(db))
    return ProviderAdminService(
        provider_repo=ProviderRepository(db),
        bank_repo=ProviderBankRepository(db),
        company_repo=ProviderCompanyRepository(db),
        delivery_repo=DocumentDeliveryRepository(db),
        audit_service=audit,
    )


def _wants_push(channel: str | None) -> bool:
    c = (channel or "push").strip().lower()
    return c in ("", "push", "both", "all")


def _wants_sms(channel: str | None) -> bool:
    c = (channel or "push").strip().lower()
    return c in ("sms", "both", "all")


def _default_title_body(body: AdminPushNotifyRequest) -> tuple[str, str]:
    event = (body.event or "custom").strip().lower()
    if body.title and body.body:
        return body.title.strip(), body.body.strip()
    if event == "account_approved":
        return "Account approved", "Your provider account has been approved."
    if event == "document_approved":
        doc = body.document_name or "document"
        return "Document approved", f"Your {doc} was approved."
    if event == "document_rejected":
        reason = body.rejection_reason or "Please resubmit."
        return "Document rejected", reason
    if event in ("payout_paid", "payout_approved", "payout_rejected"):
        amount = body.amount or 0
        return "Payout update", f"Payout status: {event} (ETB {amount:.2f})"
    title = (body.title or "Notification").strip()
    text = (body.body or title).strip()
    return title, text


@router.post(
    "/push/notify",
    operation_id="admin_push_notify",
    summary="Send push (and optional SMS) to a provider or customer",
)
async def admin_push_notify(
    body: AdminPushNotifyRequest,
    ctx: CanWritePush,
    db: Db,
) -> dict[str, Any]:
    audience = (body.audience or ("provider" if body.provider_id else "customer")).strip().lower()
    title, text = _default_title_body(body)
    if not title or not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="title and body are required")

    result: dict[str, Any] = {"ok": True, "audience": audience, "push": None, "sms": None}

    if audience == "provider":
        if not body.provider_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="providerId is required")
        if _wants_push(body.channel):
            result["push"] = await _provider_service(db).send_provider_push(
                provider_id=body.provider_id,
                title=title,
                body=text,
                route=body.route,
                ctx=ctx,
            )
        if _wants_sms(body.channel):
            provider = await ProviderRepository(db).get_by_id(body.provider_id)
            phone = (provider.phone_number if provider else None) or ""
            if phone:
                sent = await get_sms_provider().send_sms(phone, f"{title}: {text}"[:400])
                result["sms"] = {"sent": sent, "recipient": phone}
            else:
                result["sms"] = {"sent": False, "error": "no phone"}
        return result

    if not body.customer_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="customerId is required")
    if _wants_push(body.channel):
        result["push"] = await _customer_service(db).send_customer_push(
            customer_id=body.customer_id,
            title=title,
            body=text,
            route=body.route,
            ctx=ctx,
        )
    if _wants_sms(body.channel):
        customer = await CustomerRepository(db).get_by_id(body.customer_id)
        phone = (customer.phone if customer else None) or ""
        if phone:
            sent = await get_sms_provider().send_sms(phone, f"{title}: {text}"[:400])
            result["sms"] = {"sent": sent, "recipient": phone}
        else:
            result["sms"] = {"sent": False, "error": "no phone"}
    return result


async def _broadcast(
    *,
    audience: Literal["provider", "customer"],
    body: AdminBroadcastRequest,
    ctx: AdminContext,
    db: AsyncSession,
) -> dict[str, Any]:
    title = body.title.strip()
    text = body.body.strip()
    if not title or not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="title and body are required")

    if audience == "provider":
        recipients = await _provider_service(db).list_providers(include_archived=False)
        if body.active_only:
            recipients = [r for r in recipients if r.active and not r.archived_at]
    else:
        recipients = await _customer_service(db).list_customers(include_archived=False)
        if body.active_only:
            recipients = [r for r in recipients if getattr(r, "active", True)]

    attempted = 0
    sent = 0
    skipped = 0
    failed = 0
    for row in recipients:
        attempted += 1
        try:
            req = AdminPushNotifyRequest(
                audience=audience,
                provider_id=row.id if audience == "provider" else None,
                customer_id=row.id if audience == "customer" else None,
                title=title,
                body=text,
                route=body.route,
                channel=body.channel,
                event="custom",
            )
            result = await admin_push_notify(req, ctx, db)
            push_ok = not body.channel or body.channel in ("push", "both")
            sms_ok = body.channel in ("sms", "both")
            push_res = result.get("push") if isinstance(result, dict) else None
            sms_res = result.get("sms") if isinstance(result, dict) else None
            did_send = False
            if push_ok and isinstance(push_res, dict) and push_res.get("ok") is not False:
                did_send = True
            if sms_ok and isinstance(sms_res, dict) and sms_res.get("sent"):
                did_send = True
            if did_send:
                sent += 1
            else:
                skipped += 1
        except Exception:
            failed += 1

    return {
        "ok": True,
        "channel": body.channel,
        "attempted": attempted,
        "sent": sent,
        "skipped": skipped,
        "failed": failed,
    }


@router.post(
    "/push/providers/broadcast",
    operation_id="admin_push_providers_broadcast",
    summary="Broadcast push/SMS to providers",
)
async def broadcast_providers(
    body: AdminBroadcastRequest,
    ctx: CanWritePush,
    db: Db,
) -> dict[str, Any]:
    return await _broadcast(audience="provider", body=body, ctx=ctx, db=db)


@router.post(
    "/push/customers/broadcast",
    operation_id="admin_push_customers_broadcast",
    summary="Broadcast push/SMS to customers",
)
async def broadcast_customers(
    body: AdminBroadcastRequest,
    ctx: CanWritePush,
    db: Db,
) -> dict[str, Any]:
    return await _broadcast(audience="customer", body=body, ctx=ctx, db=db)
