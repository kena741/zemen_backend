"""Service for Notifications, Realtime broadcast, and central FCM dispatch."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.core.notifications.fcm import FCMService, get_fcm_service
from app.core.realtime.manager import RealtimeManager, get_realtime_manager
from app.core.sms.provider import SMSProvider, get_sms_provider
from app.domain.exceptions import EntityNotFoundError
from app.domain.notification import NotificationDomain
from app.persistence.repositories.notification_repo import NotificationRepository

logger = logging.getLogger(__name__)


def _serialize_notification_event(notif: NotificationDomain) -> dict[str, Any]:
    return {
        "id": str(notif.id),
        "userId": str(notif.user_id) if notif.user_id else None,
        "title": notif.title,
        "body": notif.body,
        "description": notif.body,
        "type": notif.type,
        "recipientRole": notif.recipient_role,
        "bookingId": str(notif.booking_id) if notif.booking_id else None,
        "actionUrl": notif.action_url,
        "data": notif.data,
        "isRead": notif.is_read,
        "createdAt": notif.created_at.isoformat(),
    }


class NotificationService:
    def __init__(
        self,
        notif_repo: NotificationRepository,
        realtime: RealtimeManager | None = None,
        fcm_service: FCMService | None = None,
        sms_provider: SMSProvider | None = None,
    ) -> None:
        self.notif_repo = notif_repo
        self.realtime = realtime or get_realtime_manager()
        self.fcm_service = fcm_service or get_fcm_service()
        self.sms_provider = sms_provider

    async def list_notifications(
        self,
        actor_id: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[NotificationDomain]:
        return await self.notif_repo.list_for_actor(
            actor_id=actor_id,
            user_id=user_id,
            role=role,
            limit=limit,
            offset=offset,
        )

    async def create_notification(
        self,
        data: dict[str, Any],
        *,
        send_realtime: bool = True,
        send_push: bool = False,
        send_sms: bool = False,
        sms_body: str | None = None,
    ) -> NotificationDomain:
        created = await self.notif_repo.create_notification(data)

        if send_realtime and created.user_id is not None:
            try:
                await self.realtime.send_to_user(
                    created.user_id,
                    "notification.created",
                    _serialize_notification_event(created),
                )
            except Exception as exc:
                logger.warning("Realtime notification.created broadcast failed: %s", exc)

        if send_push:
            await self._dispatch_push_for_notification(created)

        if send_sms:
            await self._dispatch_sms_for_notification(created, sms_body=sms_body)

        return created

    async def notify_user(
        self,
        *,
        user_id: UUID | None = None,
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
        handyman_id: UUID | None = None,
        sender_id: UUID | None = None,
        booking_id: UUID | None = None,
        recipient_role: str = "customer",
        notif_type: str = "general",
        title: str,
        body: str,
        data: dict[str, Any] | None = None,
        action_url: str | None = None,
        send_push: bool = True,
        send_sms: bool = False,
        sms_body: str | None = None,
    ) -> NotificationDomain:
        """Persist a notification, push via WebSocket/FCM, and optionally dispatch SMS."""
        return await self.create_notification(
            {
                "user_id": user_id,
                "customer_id": customer_id,
                "provider_id": provider_id,
                "handyman_id": handyman_id,
                "sender_id": sender_id,
                "booking_id": booking_id,
                "recipient_role": recipient_role,
                "type": notif_type,
                "title": title,
                "body": body,
                "data": data,
                "action_url": action_url,
            },
            send_realtime=True,
            send_push=send_push,
            send_sms=send_sms,
            sms_body=sms_body,
        )

    async def _dispatch_push_for_notification(self, notif: NotificationDomain) -> None:
        if not notif.title and not notif.body:
            return
        try:
            tokens = await self.notif_repo.get_user_fcm_tokens(
                user_id=notif.user_id,
                customer_id=notif.customer_id,
                provider_id=notif.provider_id,
                handyman_id=notif.handyman_id,
            )
            if not tokens:
                return
            payload: dict[str, Any] = dict(notif.data or {})
            payload.setdefault("notification_id", str(notif.id))
            payload.setdefault("type", notif.type)
            if notif.booking_id:
                payload.setdefault("booking_id", str(notif.booking_id))
            if notif.action_url:
                payload.setdefault("route", notif.action_url)

            await self.fcm_service.send_multicast(
                tokens=tokens,
                title=notif.title or "Notification",
                body=notif.body or "",
                data=payload,
            )
        except Exception as exc:
            logger.warning("FCM notification dispatch failed: %s", exc)

    async def _dispatch_sms_for_notification(
        self,
        notif: NotificationDomain,
        *,
        sms_body: str | None = None,
    ) -> None:
        title = (notif.title or "").strip()
        body = (notif.body or "").strip()
        message = (sms_body or "").strip()
        if not message:
            if title and body:
                message = f"Zemen Service - {title}: {body}"
            elif body or title:
                message = f"Zemen Service - {body or title}"
            else:
                return

        try:
            phones = await self.notif_repo.get_user_phones(
                user_id=notif.user_id,
                customer_id=notif.customer_id,
                provider_id=notif.provider_id,
                handyman_id=notif.handyman_id,
            )
            if not isinstance(phones, (list, tuple, set)) or not phones:
                return
            provider = self.sms_provider or get_sms_provider()
            for phone in phones:
                await provider.send_sms(phone, message)
        except Exception as exc:
            logger.warning("SMS notification dispatch failed: %s", exc)

    async def mark_read(self, notification_id: UUID) -> bool:
        marked = await self.notif_repo.mark_as_read(notification_id)
        if not marked:
            raise EntityNotFoundError("Notification", notification_id)
        return True

    async def mark_ids_read(
        self,
        actor_id: list[UUID] | UUID,
        ids: list[UUID],
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        count = await self.notif_repo.mark_ids_read(
            actor_id=actor_id,
            ids=ids,
            user_id=user_id,
            role=role,
        )
        if count > 0 and user_id is not None:
            try:
                await self.realtime.send_to_user(
                    user_id,
                    "notification.read",
                    {"ids": [str(i) for i in ids], "count": count},
                )
            except Exception as exc:
                logger.warning("Realtime notification.read broadcast failed: %s", exc)
        return count

    async def mark_all_read(
        self,
        actor_id: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        count = await self.notif_repo.mark_all_read(
            actor_id=actor_id,
            user_id=user_id,
            role=role,
        )
        if count > 0 and user_id is not None:
            try:
                await self.realtime.send_to_user(
                    user_id,
                    "notification.read",
                    {"all": True, "count": count},
                )
            except Exception as exc:
                logger.warning("Realtime notification.read broadcast failed: %s", exc)
        return count

    async def delete_notifications(
        self,
        actor_id: list[UUID] | UUID,
        ids: list[UUID] | None = None,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        count = await self.notif_repo.delete_owned(
            actor_id=actor_id,
            ids=ids,
            user_id=user_id,
            role=role,
        )
        if count > 0 and user_id is not None:
            try:
                await self.realtime.send_to_user(
                    user_id,
                    "notification.deleted",
                    {"ids": [str(i) for i in ids] if ids else None, "count": count},
                )
            except Exception as exc:
                logger.warning("Realtime notification.deleted broadcast failed: %s", exc)
        return count

    async def get_unread_count(
        self,
        actor_id: list[UUID] | UUID,
        *,
        user_id: UUID | None = None,
        role: str | None = None,
    ) -> int:
        return await self.notif_repo.count_unread(
            actor_id=actor_id,
            user_id=user_id,
            role=role,
        )

    async def send_push_notification(
        self,
        fcm_token: str | None,
        title: str,
        body: str,
        data: dict[str, str] | None = None,
    ) -> bool:
        if not fcm_token or not fcm_token.strip():
            return False
        res = await self.fcm_service.send_to_token(
            token=fcm_token.strip(),
            title=title,
            body=body,
            data=data,
        )
        return bool(res.get("sent"))
