"""Service for normalized Chat messaging, Inbox aggregation, Realtime broadcast, and FCM fallback."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from app.core.notifications.fcm import FCMService, get_fcm_service
from app.core.realtime.manager import RealtimeManager, get_realtime_manager
from app.domain.chat import ChatInboxDomain, ChatMessageDomain
from app.domain.exceptions import EntityNotFoundError, ValidationError
from app.persistence.repositories.chat_repo import ChatRepository

logger = logging.getLogger(__name__)

ALLOWED_TYPES = frozenset({"text", "image", "video", "audio", "file"})


def _serialize_message_event(msg: ChatMessageDomain) -> dict[str, Any]:
    return {
        "id": str(msg.id),
        "chatID": str(msg.id),
        "conversationId": str(msg.conversation_id),
        "senderId": str(msg.sender_id),
        "receiverId": str(msg.receiver_id),
        "clientMessageId": msg.client_message_id,
        "message": msg.body,
        "body": msg.body,
        "mediaUrl": msg.media_url,
        "type": msg.message_type,
        "seen": msg.seen,
        "readAt": msg.read_at.isoformat() if msg.read_at else None,
        "timestamp": msg.created_at.isoformat(),
        "updatedAt": msg.updated_at.isoformat(),
    }


class ChatService:
    def __init__(
        self,
        chat_repo: ChatRepository,
        realtime: RealtimeManager | None = None,
        fcm_service: FCMService | None = None,
    ) -> None:
        self.chat_repo = chat_repo
        self.realtime = realtime or get_realtime_manager()
        self.fcm_service = fcm_service or get_fcm_service()

    async def _resolve_peer(self, peer_id: str | UUID) -> UUID:
        raw = str(peer_id).strip()
        if not raw:
            raise ValidationError("peer_id is required.")
        resolved = await self.chat_repo.resolve_user_id(raw)
        if resolved is None:
            raise EntityNotFoundError("User", raw)
        return resolved

    async def send_message(
        self,
        sender_id: UUID,
        receiver_id: str | UUID,
        message: str | None = None,
        media_url: str | None = None,
        msg_type: str = "text",
        chat_id: str | None = None,
        booking_id: UUID | None = None,
    ) -> ChatMessageDomain:
        kind = (msg_type or "text").strip().lower() or "text"
        if kind not in ALLOWED_TYPES:
            raise ValidationError(
                f"Invalid message type '{kind}'. Allowed: {', '.join(sorted(ALLOWED_TYPES))}."
            )

        clean_body = (message or "").strip() or None
        clean_media = (media_url or "").strip() or None
        if not clean_body and not clean_media:
            raise ValidationError("Message text or mediaUrl must be provided.")

        peer_user_id = await self._resolve_peer(receiver_id)
        if sender_id == peer_user_id:
            raise ValidationError("Cannot send message to yourself.")

        clean_client_id = (chat_id or "").strip() or None
        msg = await self.chat_repo.insert_message(
            sender_id=sender_id,
            receiver_id=peer_user_id,
            body=clean_body,
            media_url=clean_media,
            message_type=kind,
            client_message_id=clean_client_id,
            booking_id=booking_id,
        )

        # Broadcast realtime WebSocket event to both participants
        try:
            await self.realtime.send_to_users(
                [sender_id, peer_user_id],
                "chat.message.created",
                _serialize_message_event(msg),
            )
        except Exception as exc:
            logger.warning("Realtime chat broadcast failed: %s", exc)

        # Push via central FCM when recipient is offline on WebSocket
        if not self.realtime.is_online(peer_user_id):
            try:
                tokens = await self.chat_repo.get_user_fcm_tokens(peer_user_id)
                if tokens:
                    preview = clean_body or "[Media]"
                    await self.fcm_service.send_multicast(
                        tokens=tokens,
                        title="New message",
                        body=preview[:200],
                        data={
                            "type": "chat_message",
                            "conversation_id": str(msg.conversation_id),
                            "sender_id": str(sender_id),
                            "message_id": str(msg.id),
                        },
                    )
            except Exception as exc:
                logger.warning("Chat FCM fallback failed: %s", exc)

        return msg

    async def list_conversation(
        self,
        user_id: UUID,
        peer_id: str | UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ChatMessageDomain]:
        peer_user_id = await self._resolve_peer(peer_id)
        return await self.chat_repo.list_messages(
            user_id=user_id,
            peer_id=peer_user_id,
            limit=limit,
            offset=offset,
        )

    async def list_inbox(
        self,
        user_id: UUID,
        *,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChatInboxDomain]:
        return await self.chat_repo.list_inbox(
            user_id=user_id,
            include_archived=include_archived,
            limit=limit,
            offset=offset,
        )

    async def mark_seen(self, user_id: UUID, peer_id: str | UUID) -> int:
        peer_user_id = await self._resolve_peer(peer_id)
        count = await self.chat_repo.mark_messages_seen(user_id=user_id, peer_id=peer_user_id)
        try:
            await self.realtime.send_to_users(
                [user_id, peer_user_id],
                "chat.messages.seen",
                {
                    "readerId": str(user_id),
                    "peerId": str(peer_user_id),
                    "count": count,
                },
            )
        except Exception as exc:
            logger.warning("Realtime chat.messages.seen broadcast failed: %s", exc)
        return count

    async def set_archived(self, user_id: UUID, peer_id: str | UUID, archived: bool) -> bool:
        peer_user_id = await self._resolve_peer(peer_id)
        return await self.chat_repo.set_archived(
            user_id=user_id,
            peer_id=peer_user_id,
            archived=archived,
        )

    async def get_unread_count(self, user_id: UUID) -> int:
        return await self.chat_repo.count_unread_messages(user_id=user_id)

    async def edit_message(
        self,
        user_id: UUID,
        peer_id: str | UUID,
        chat_id: str,
        message: str | None = None,
    ) -> ChatMessageDomain:
        """Edit an existing message's text body and broadcast the update."""
        clean_body = (message or "").strip() or None
        if not clean_body:
            raise ValidationError("Message text must be provided.")
        clean_chat_id = (chat_id or "").strip()
        if not clean_chat_id:
            raise ValidationError("chat_id is required.")

        peer_user_id = await self._resolve_peer(peer_id)
        if user_id == peer_user_id:
            raise ValidationError("Cannot edit message in self conversation.")

        msg = await self.chat_repo.edit_message(
            user_id=user_id,
            peer_id=peer_user_id,
            chat_id=clean_chat_id,
            body=clean_body,
        )
        try:
            await self.realtime.send_to_users(
                [user_id, peer_user_id],
                "chat.message.updated",
                _serialize_message_event(msg),
            )
        except Exception as exc:
            logger.warning("Realtime chat.message.updated broadcast failed: %s", exc)
        return msg

    async def delete_message(self, user_id: UUID, peer_id: str | UUID, chat_id: str) -> bool:
        peer_user_id = await self._resolve_peer(peer_id)
        msg_id, conv_id, _ = await self.chat_repo.delete_message(
            user_id=user_id,
            peer_id=peer_user_id,
            chat_id=chat_id,
        )
        try:
            await self.realtime.send_to_users(
                [user_id, peer_user_id],
                "chat.message.deleted",
                {
                    "messageId": str(msg_id),
                    "conversationId": str(conv_id),
                },
            )
        except Exception as exc:
            logger.warning("Realtime chat.message.deleted broadcast failed: %s", exc)
        return True

    async def clear_conversation(self, user_id: UUID, peer_id: str | UUID) -> int:
        peer_user_id = await self._resolve_peer(peer_id)
        return await self.chat_repo.clear_conversation(
            user_id=user_id,
            peer_id=peer_user_id,
        )
