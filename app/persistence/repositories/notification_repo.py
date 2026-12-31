"""Repository for canonical Notifications."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.utils.phone import normalize_ethiopian_phone
from app.domain.notification import NotificationDomain
from app.persistence.sqlalchemy.models.identity import Customer, Handyman, Provider
from app.persistence.sqlalchemy.models.social import Notification
from app.persistence.sqlalchemy.models.users import User


class NotificationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def to_domain(entity: Notification) -> NotificationDomain:
        return NotificationDomain(
            id=entity.id,
            user_id=entity.user_id,
            customer_id=entity.customer_id,
            provider_id=entity.provider_id,
            handyman_id=entity.handyman_id,
            sender_id=entity.sender_id,
            booking_id=entity.booking_id,
            recipient_role=entity.recipient_role,
            type=entity.type,
            title=entity.title,
            body=entity.body,
            data=entity.data,
            action_url=entity.action_url,
            is_read=entity.is_read,
            read_at=entity.read_at,
            created_at=entity.created_at,
        )

    async def _resolve_user_id(
        self,
        *,
        user_id: UUID | None,
        customer_id: UUID | None,
        provider_id: UUID | None,
        handyman_id: UUID | None,
    ) -> UUID | None:
        if user_id is not None:
            return user_id
        for model, profile_id in (
            (Customer, customer_id),
            (Provider, provider_id),
            (Handyman, handyman_id),
        ):
            if profile_id is not None:
                uid = (
                    await self.session.execute(select(model.user_id).where(model.id == profile_id))
                ).scalar_one_or_none()
                if uid is not None:
                    return uid
        return None

    @staticmethod
    def _build_actor_lookups(
        *,
        user_id: UUID | None = None,
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
        handyman_id: UUID | None = None,
    ) -> list[tuple[type[Customer] | type[Provider] | type[Handyman], Any]]:
        lookups: list[tuple[type[Customer] | type[Provider] | type[Handyman], Any]] = []
        if customer_id is not None:
            lookups.append((Customer, Customer.id == customer_id))
        if provider_id is not None:
            lookups.append((Provider, Provider.id == provider_id))
        if handyman_id is not None:
            lookups.append((Handyman, Handyman.id == handyman_id))
        if user_id is not None and not lookups:
            lookups.extend(
                [
                    (Customer, Customer.user_id == user_id),
                    (Provider, Provider.user_id == user_id),
                    (Handyman, Handyman.user_id == user_id),
                ]
            )
        return lookups

    async def get_user_fcm_tokens(
        self,
        *,
        user_id: UUID | None = None,
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
        handyman_id: UUID | None = None,
    ) -> list[str]:
        tokens: list[str] = []
        lookups = self._build_actor_lookups(
            user_id=user_id,
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
        )
        for model, cond in lookups:
            rows = (
                await self.session.execute(
                    select(model.fcm_token).where(cond, model.fcm_token.is_not(None))
                )
            ).scalars().all()
            for tok in rows:
                clean = (tok or "").strip()
                if clean and clean not in tokens:
                    tokens.append(clean)
        return tokens

    async def get_user_phones(
        self,
        *,
        user_id: UUID | None = None,
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
        handyman_id: UUID | None = None,
    ) -> list[str]:
        """Resolve normalized phone numbers for the target customer/provider/handyman/user."""
        phones: list[str] = []
        phone_cols = {
            Customer: Customer.phone,
            Provider: Provider.phone_number,
            Handyman: Handyman.phone_number,
        }
        lookups = self._build_actor_lookups(
            user_id=user_id,
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
        )
        for model, cond in lookups:
            phone_col = phone_cols[model]
            rows = (
                await self.session.execute(select(phone_col).where(cond, phone_col.is_not(None)))
            ).scalars().all()
            for raw in rows:
                if raw and str(raw).strip():
                    norm = normalize_ethiopian_phone(str(raw))
                    if norm and norm not in phones:
                        phones.append(norm)

        if not phones and user_id is not None:
            user_phone = (
                await self.session.execute(
                    select(User.phone).where(
                        User.id == user_id,
                        User.deleted_at.is_(None),
                        User.phone.is_not(None),
                    )
                )
            ).scalar_one_or_none()
            if user_phone and str(user_phone).strip():
                norm = normalize_ethiopian_phone(str(user_phone))
                if norm and norm not in phones:
                    phones.append(norm)
        return phones

    async def create_notification(self, data: dict[str, Any]) -> NotificationDomain:
        now = datetime.now(timezone.utc)
        customer_id = data.get("customer_id")
        provider_id = data.get("provider_id")
        handyman_id = data.get("handyman_id")
        user_id = await self._resolve_user_id(
            user_id=data.get("user_id"),
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
        )
        body = data.get("body")
        if body is None:
            body = data.get("description")

        entity = Notification(
            id=data.get("id") or uuid4(),
            user_id=user_id,
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
            sender_id=data.get("sender_id"),
            booking_id=data.get("booking_id"),
            recipient_role=data.get("recipient_role") or "customer",
            type=data.get("type") or "general",
            title=data.get("title"),
            body=body,
            data=data.get("data"),
            action_url=data.get("action_url"),
            is_read=False,
            created_at=now,
        )
        self.session.add(entity)
        await self.session.commit()
        await self.session.refresh(entity)
        return self.to_domain(entity)

    def _actor_filter(
        self,
        actor_ids: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ):
        ids = [actor_ids] if isinstance(actor_ids, UUID) else [i for i in actor_ids if i is not None]
        clauses = []
        if user_id is not None:
            clauses.append(Notification.user_id == user_id)
        if ids:
            clauses.extend(
                [
                    Notification.user_id.in_(ids),
                    Notification.customer_id.in_(ids),
                    Notification.provider_id.in_(ids),
                    Notification.handyman_id.in_(ids),
                ]
            )
        if not clauses:
            return None
        owner = or_(*clauses)
        if role:
            return (owner) & (Notification.recipient_role == role)
        return owner

    async def list_for_actor(
        self,
        actor_id: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[NotificationDomain]:
        filt = self._actor_filter(actor_id, user_id=user_id, role=role)
        if filt is None:
            return []
        stmt = (
            select(Notification)
            .where(filt)
            .order_by(Notification.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.session.execute(stmt)
        return [self.to_domain(n) for n in res.scalars().all()]

    async def mark_as_read(self, notification_id: UUID) -> bool:
        now = datetime.now(timezone.utc)
        stmt = (
            update(Notification)
            .where(Notification.id == notification_id)
            .values(is_read=True, read_at=now)
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return bool(res.rowcount and res.rowcount > 0)

    async def mark_ids_read(
        self,
        actor_id: list[UUID] | UUID,
        ids: list[UUID],
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        if not ids:
            return 0
        filt = self._actor_filter(actor_id, user_id=user_id, role=role)
        if filt is None:
            return 0
        now = datetime.now(timezone.utc)
        stmt = (
            update(Notification)
            .where(filt, Notification.id.in_(ids), Notification.is_read.is_(False))
            .values(is_read=True, read_at=now)
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return int(res.rowcount or 0)

    async def mark_all_read(
        self,
        actor_id: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        filt = self._actor_filter(actor_id, user_id=user_id, role=role)
        if filt is None:
            return 0
        now = datetime.now(timezone.utc)
        stmt = (
            update(Notification)
            .where(filt, Notification.is_read.is_(False))
            .values(is_read=True, read_at=now)
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return int(res.rowcount or 0)

    async def delete_owned(
        self,
        actor_id: list[UUID] | UUID,
        ids: list[UUID] | None = None,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        filt = self._actor_filter(actor_id, user_id=user_id, role=role)
        if filt is None:
            return 0
        stmt = delete(Notification).where(filt)
        if ids:
            stmt = stmt.where(Notification.id.in_(ids))
        res = await self.session.execute(stmt)
        await self.session.commit()
        return int(res.rowcount or 0)

    async def count_unread(
        self,
        actor_id: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        filt = self._actor_filter(actor_id, user_id=user_id, role=role)
        if filt is None:
            return 0
        stmt = select(func.count(Notification.id)).where(filt, Notification.is_read.is_(False))
        res = await self.session.execute(stmt)
        return int(res.scalar_one() or 0)
