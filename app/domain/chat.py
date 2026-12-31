"""Domain models for normalized Chat conversations, participants, and messages."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID


@dataclass
class ChatMessageDomain:
    id: UUID
    conversation_id: UUID
    sender_id: UUID
    receiver_id: UUID
    client_message_id: str | None = None
    message_type: str = "text"
    body: str | None = None
    media_url: str | None = None
    seen: bool = False
    read_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def chat_id(self) -> str:
        return str(self.id)

    @property
    def message(self) -> str | None:
        return self.body

    @property
    def type(self) -> str:
        return self.message_type

    @property
    def timestamp(self) -> datetime:
        return self.created_at


@dataclass
class ChatInboxDomain:
    conversation_id: UUID
    peer_id: UUID
    sender_id: UUID | None = None
    receiver_id: UUID | None = None
    last_message: str | None = None
    media_url: str | None = None
    message_type: str = "text"
    last_message_at: datetime | None = None
    unread_count: int = 0
    seen: bool = True
    is_archived: bool = False
    booking_id: UUID | None = None
    peer_name: str | None = None
    peer_image: str | None = None

    @property
    def id(self) -> UUID:
        return self.conversation_id

    @property
    def type(self) -> str:
        return self.message_type

    @property
    def timestamp(self) -> datetime | None:
        return self.last_message_at

    @property
    def archive(self) -> bool:
        return self.is_archived
