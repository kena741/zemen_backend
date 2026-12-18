"""Shared best-effort notification dispatcher for booking lifecycle and payment events."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.core.services.notification_service import NotificationService

logger = logging.getLogger(__name__)


async def notify_booking_event(
    notification_service: NotificationService,
    *,
    booking_id: UUID,
    recipient_role: str,
    notif_type: str,
    title: str,
    body: str,
    user_id: UUID | None = None,
    customer_id: UUID | None = None,
    provider_id: UUID | None = None,
    handyman_id: UUID | None = None,
    sender_id: UUID | None = None,
    extra_data: dict[str, Any] | None = None,
    send_sms: bool = True,
    sms_body: str | None = None,
) -> None:
    """Persist an in-app notification, emit WebSocket event, send FCM push, and send SMS safely."""
    if not any((user_id, customer_id, provider_id, handyman_id)):
        return

    route = f"/bookings/{booking_id}"
    payload: dict[str, Any] = {"route": route, "booking_id": str(booking_id)}
    if extra_data:
        payload.update(extra_data)

    try:
        await notification_service.notify_user(
            user_id=user_id,
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
            sender_id=sender_id,
            booking_id=booking_id,
            recipient_role=recipient_role,
            notif_type=notif_type,
            title=title,
            body=body,
            data=payload,
            action_url=route,
            send_push=True,
            send_sms=send_sms,
            sms_body=sms_body,
        )
    except Exception as exc:
        logger.warning(
            "Booking notification '%s' failed for booking %s (%s): %s",
            notif_type,
            booking_id,
            recipient_role,
            exc,
        )
