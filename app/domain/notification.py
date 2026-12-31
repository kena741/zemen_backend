"""Domain models for User and Push Notifications."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID


@dataclass
class NotificationDomain:
    id: UUID
    user_id: UUID | None = None
    customer_id: UUID | None = None
    provider_id: UUID | None = None
    handyman_id: UUID | None = None
    sender_id: UUID | None = None
    booking_id: UUID | None = None
    recipient_role: str = "customer"
    type: str = "general"
    title: str | None = None
    body: str | None = None
    data: dict[str, Any] | None = None
    action_url: str | None = None
    is_read: bool = False
    read_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def description(self) -> str | None:
        return self.body
