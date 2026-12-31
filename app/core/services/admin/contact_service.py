"""Admin contact-message list/update."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.persistence.sqlalchemy.models.social import ContactMessage


class ContactAdminService:
    def __init__(self, db: AsyncSession, audit_service: AdminAuditService) -> None:
        self.db = db
        self.audit_service = audit_service

    def _to_dict(self, row: ContactMessage) -> dict[str, Any]:
        name = f"{row.first_name} {row.last_name}".strip()
        return {
            "id": str(row.id),
            "name": name,
            "first_name": row.first_name,
            "last_name": row.last_name,
            "email": row.email,
            "phone": row.phone,
            "subject": row.subject,
            "message": row.message,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }

    async def list_messages(self, q: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        stmt = select(ContactMessage).order_by(ContactMessage.created_at.desc()).limit(limit)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    ContactMessage.first_name.ilike(like),
                    ContactMessage.last_name.ilike(like),
                    ContactMessage.email.ilike(like),
                    ContactMessage.subject.ilike(like),
                    ContactMessage.message.ilike(like),
                )
            )
        rows = (await self.db.execute(stmt)).scalars().all()
        return [self._to_dict(r) for r in rows]

    async def get_message(self, message_id: UUID) -> dict[str, Any]:
        row = (
            await self.db.execute(select(ContactMessage).where(ContactMessage.id == message_id))
        ).scalar_one_or_none()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact message not found")
        return self._to_dict(row)

    async def patch_message(
        self,
        message_id: UUID,
        patch: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        allowed = {"subject", "message", "first_name", "last_name", "email", "phone"}
        values = {k: v for k, v in patch.items() if k in allowed and v is not None}
        if not values:
            return await self.get_message(message_id)

        stmt = (
            update(ContactMessage)
            .where(ContactMessage.id == message_id)
            .values(**values)
            .returning(ContactMessage)
        )
        row = (await self.db.execute(stmt)).scalar_one_or_none()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact message not found")
        await self.audit_service.log_action(
            action="update",
            resource_type="contact_message",
            resource_id=str(message_id),
            summary=f"Updated contact message {message_id}",
            ctx=ctx,
        )
        return self._to_dict(row)
