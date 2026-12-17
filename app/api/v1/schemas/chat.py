"""Pydantic schemas for normalized Chat conversations, messages, and inbox."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.api.v1.schemas.base import MobileApiSchema


class ChatMessageOut(MobileApiSchema):
    id: UUID
    conversation_id: UUID = Field(serialization_alias="conversationId")
    chat_id: str = Field(serialization_alias="chatID")
    sender_id: UUID = Field(serialization_alias="senderId")
    receiver_id: UUID = Field(serialization_alias="receiverId")
    client_message_id: str | None = Field(default=None, serialization_alias="clientMessageId")
    message: str | None = None
    body: str | None = None
    media_url: str | None = Field(default=None, serialization_alias="mediaUrl")
    seen: bool = False
    read_at: datetime | None = Field(default=None, serialization_alias="readAt")
    type: str = "text"
    timestamp: datetime
    updated_at: datetime | None = Field(default=None, serialization_alias="updatedAt")


class ChatInboxOut(MobileApiSchema):
    id: UUID
    conversation_id: UUID = Field(serialization_alias="conversationId")
    peer_id: UUID = Field(serialization_alias="peerId")
    sender_id: UUID | None = Field(default=None, serialization_alias="senderId")
    receiver_id: UUID | None = Field(default=None, serialization_alias="receiverId")
    last_message: str | None = Field(default=None, serialization_alias="lastMessage")
    media_url: str | None = Field(default=None, serialization_alias="mediaUrl")
    seen: bool = True
    unread_count: int = Field(default=0, serialization_alias="unreadCount")
    type: str | None = "text"
    timestamp: datetime | None = None
    archive: bool = False
    booking_id: UUID | None = Field(default=None, serialization_alias="bookingId")
    peer_name: str | None = Field(default=None, serialization_alias="peerName")
    peer_image: str | None = Field(default=None, serialization_alias="peerImage")


class ChatMessageSend(MobileApiSchema):
    receiver_id: str = Field(alias="receiverId")
    message: str | None = None
    media_url: str | None = Field(default=None, alias="mediaUrl")
    type: str | None = "text"
    chat_id: str | None = Field(default=None, alias="chatID")
    booking_id: UUID | None = Field(default=None, alias="bookingId")


class MarkSeenBody(MobileApiSchema):
    peer_id: str = Field(alias="peerId")


class ChatSendBody(MobileApiSchema):
    message: str | None = None
    media_url: str | None = Field(default=None, alias="mediaUrl")
    type: str = "text"
    sender_id: str | None = Field(default=None, alias="senderId")
    chat_id: str | None = Field(default=None, alias="chatID")
    booking_id: UUID | None = Field(default=None, alias="bookingId")


class ChatEditBody(MobileApiSchema):
    message: str | None = Field(default=None, max_length=10000)
    body: str | None = Field(default=None, max_length=10000)


class ChatArchiveBody(MobileApiSchema):
    archive: bool = True


class ChatBulkResult(MobileApiSchema):
    count: int
