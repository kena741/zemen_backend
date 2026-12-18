"""Service for admin actions on user authentication accounts."""

from __future__ import annotations

import secrets
import string
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select

from app.core.auth.hashing import hash_password
from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.core.sms.provider import SMSProvider, get_sms_provider
from app.core.utils.phone import normalize_ethiopian_phone
from app.persistence.repositories.auth_repo import AuthRepository
from app.persistence.sqlalchemy.models.admin import Admin
from app.persistence.sqlalchemy.models.identity import Customer, Handyman, Provider
from app.persistence.sqlalchemy.models.users import User


def generate_temp_password(length: int = 10) -> str:
    """Generate a random temporary password."""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def build_customer_account_sms(first_name: str, password: str) -> str:
    """Build the onboarding SMS message sent when an admin creates a customer."""
    name = (first_name or "Customer").strip() or "Customer"
    return (
        f"Hello {name}! Thank you for choosing Zemen Service. "
        f"Your Zemen Service customer account has been opened. "
        f"Log in with your phone number and this temporary password: {password}. "
        f"You can change your password after logging in."
    )


def build_temporary_password_sms(first_name: str, password: str) -> str:
    """Build the SMS message sent when an admin resets a user's temporary password."""
    name = (first_name or "there").strip() or "there"
    return (
        f"Hello {name}! A new temporary password has been generated for your Zemen Service account. "
        f"Log in with your phone number and this temporary password: {password}. "
        f"You can change your password after logging in."
    )


async def dispatch_password_sms(
    recipient: str,
    message: str,
    sms_provider: SMSProvider | None = None,
) -> dict[str, Any]:
    """Send a password notification SMS via the configured provider."""
    provider = sms_provider or get_sms_provider()
    sent = await provider.send_sms(recipient, message)
    if sent:
        return {"sent": True, "recipient": recipient}
    return {"sent": False, "recipient": recipient, "error": "SMS send failed"}


class AdminUserAccountService:
    """Service for admin password-reset and SMS operations on users."""

    def __init__(
        self,
        auth_repo: AuthRepository,
        audit_service: AdminAuditService,
        sms_provider: SMSProvider | None = None,
    ) -> None:
        self.auth_repo = auth_repo
        self.audit_service = audit_service
        self.sms_provider = sms_provider

    async def _resolve_contact(
        self,
        user_id: UUID,
        fallback_phone: str | None,
    ) -> tuple[str, str]:
        session = self.auth_repo.session
        first_name: str | None = None
        phone: str | None = (
            fallback_phone.strip() if fallback_phone and fallback_phone.strip() else None
        )

        for model, name_attr, phone_attr in (
            (Customer, "first_name", "phone"),
            (Provider, "first_name", "phone_number"),
            (Handyman, "first_name", "phone_number"),
            (Admin, "full_name", None),
        ):
            row = (
                await session.execute(select(model).where(model.user_id == user_id).limit(1))
            ).scalar_one_or_none()
            if row is None:
                continue
            if first_name is None:
                raw_name = getattr(row, name_attr, None)
                if raw_name and str(raw_name).strip():
                    first_name = str(raw_name).strip().split()[0]
            if phone is None and phone_attr is not None:
                raw_phone = getattr(row, phone_attr, None)
                if raw_phone and str(raw_phone).strip():
                    phone = str(raw_phone).strip()

        if not phone:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User does not have a phone number",
            )
        return first_name or "there", normalize_ethiopian_phone(phone)

    async def send_temporary_password(
        self,
        user_id: UUID,
        password: str | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        """Generate a new temporary password, send it by SMS, and update credentials."""
        user = (
            await self.auth_repo.session.execute(
                select(User).where(User.id == user_id, User.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        first_name, recipient = await self._resolve_contact(user_id, user.phone)

        temp_pwd = (password or "").strip() or generate_temp_password()
        if len(temp_pwd) < 6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password must be at least 6 characters",
            )

        message = build_temporary_password_sms(first_name=first_name, password=temp_pwd)
        sms_result = await dispatch_password_sms(
            recipient=recipient,
            message=message,
            sms_provider=self.sms_provider,
        )
        if not sms_result["sent"]:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to send temporary password SMS",
            )

        await self.auth_repo.update_password(user_id, hash_password(temp_pwd))
        await self.auth_repo.revoke_refresh_tokens(user_id)

        await self.audit_service.log_action(
            action="users.send_temporary_password",
            resource_type="user",
            resource_id=str(user_id),
            summary=f"Generated temporary password and sent SMS to {recipient}",
            ctx=ctx,
            metadata={"user_id": str(user_id), "recipient": recipient, "sms_sent": True},
        )

        return {
            "ok": True,
            "user_id": user_id,
            "temporary_password": temp_pwd,
            "sms": sms_result,
        }
