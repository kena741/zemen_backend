"""Repository for normalized Chat conversations, participants, and messages."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.chat import ChatInboxDomain, ChatMessageDomain
from app.domain.exceptions import EntityNotFoundError, PermissionDeniedError
from app.persistence.sqlalchemy.models.identity import Customer, Handyman, Provider
from app.persistence.sqlalchemy.models.social import ChatConversation, ChatMessage, ChatParticipant
from app.persistence.sqlalchemy.models.users import User


def _parse_uuid(value: str | UUID | None) -> UUID | None:
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


def _ordered_pair(u1: UUID, u2: UUID) -> tuple[UUID, UUID]:
    return (u1, u2) if str(u1) <= str(u2) else (u2, u1)


def _preview_text(body: str | None, media_url: str | None) -> str:
    if body:
        return body[:200]
    if media_url:
        return "[Media]"
    return ""


class ChatRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def to_message_domain(entity: ChatMessage, *, receiver_id: UUID) -> ChatMessageDomain:
        return ChatMessageDomain(
            id=entity.id,
            conversation_id=entity.conversation_id,
            sender_id=entity.sender_id,
            receiver_id=receiver_id,
            client_message_id=entity.client_message_id,
            message_type=entity.message_type or "text",
            body=entity.body,
            media_url=entity.media_url,
            seen=entity.read_at is not None,
            read_at=entity.read_at,
            deleted_at=entity.deleted_at,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    async def resolve_user_id(self, actor_id: str | UUID) -> UUID | None:
        """Resolve a canonical user_id or profile ID (customer/provider/handyman) to users.id."""
        uid = _parse_uuid(actor_id)
        if uid is None:
            return None

        direct = (
            await self.session.execute(
                select(User.id).where(User.id == uid, User.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if direct is not None:
            return direct

        for model in (Customer, Provider, Handyman):
            linked = (
                await self.session.execute(select(model.user_id).where(model.id == uid))
            ).scalar_one_or_none()
            if linked is not None:
                return linked

        return None

    async def get_peer_profiles(
        self, user_ids: list[UUID]
    ) -> dict[UUID, tuple[str | None, str | None]]:
        """Batch-fetch (display_name, avatar_url) per canonical user_id."""
        if not user_ids:
            return {}
        unique_ids = list(dict.fromkeys(user_ids))
        profiles: dict[UUID, tuple[str | None, str | None]] = {}

        cust_rows = (
            await self.session.execute(
                select(
                    Customer.user_id,
                    Customer.first_name,
                    Customer.last_name,
                    Customer.profile_pic,
                ).where(Customer.user_id.in_(unique_ids))
            )
        ).all()
        for user_id, first, last, pic in cust_rows:
            if user_id is None:
                continue
            name = " ".join(part for part in (first, last) if part).strip() or None
            profiles[user_id] = (name, pic)

        prov_rows = (
            await self.session.execute(
                select(
                    Provider.user_id,
                    Provider.first_name,
                    Provider.last_name,
                    Provider.user_name,
                    Provider.profile_image,
                ).where(Provider.user_id.in_(unique_ids))
            )
        ).all()
        for user_id, first, last, uname, pic in prov_rows:
            name = " ".join(part for part in (first, last) if part).strip() or uname or None
            existing_name, existing_pic = profiles.get(user_id, (None, None))
            profiles[user_id] = (name or existing_name, pic or existing_pic)

        handy_rows = (
            await self.session.execute(
                select(
                    Handyman.user_id,
                    Handyman.first_name,
                    Handyman.last_name,
                    Handyman.user_name,
                    Handyman.profile_image,
                ).where(Handyman.user_id.in_(unique_ids))
            )
        ).all()
        for user_id, first, last, uname, pic in handy_rows:
            if user_id is None:
                continue
            name = " ".join(part for part in (first, last) if part).strip() or uname or None
            existing_name, existing_pic = profiles.get(user_id, (None, None))
            profiles[user_id] = (existing_name or name, existing_pic or pic)

        return profiles

    async def get_user_fcm_tokens(self, user_id: UUID) -> list[str]:
        """Collect deduplicated non-empty FCM tokens registered for a user across profiles."""
        tokens: list[str] = []
        for model in (Customer, Provider, Handyman):
            rows = (
                await self.session.execute(
                    select(model.fcm_token).where(
                        model.user_id == user_id,
                        model.fcm_token.is_not(None),
                    )
                )
            ).scalars().all()
            for tok in rows:
                clean = (tok or "").strip()
                if clean and clean not in tokens:
                    tokens.append(clean)
        return tokens

    async def find_conversation(self, user_a: UUID, user_b: UUID) -> ChatConversation | None:
        p1, p2 = _ordered_pair(user_a, user_b)
        return (
            await self.session.execute(
                select(ChatConversation).where(
                    ChatConversation.participant_one_id == p1,
                    ChatConversation.participant_two_id == p2,
                )
            )
        ).scalar_one_or_none()

    async def get_or_create_conversation(
        self,
        user_a: UUID,
        user_b: UUID,
        booking_id: UUID | None = None,
    ) -> ChatConversation:
        p1, p2 = _ordered_pair(user_a, user_b)
        conv = await self.find_conversation(p1, p2)
        if conv is None:
            now = datetime.now(timezone.utc)
            stmt = (
                pg_insert(ChatConversation)
                .values(
                    id=uuid4(),
                    participant_one_id=p1,
                    participant_two_id=p2,
                    booking_id=booking_id,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(
                    index_elements=["participant_one_id", "participant_two_id"]
                )
            )
            await self.session.execute(stmt)
            conv = await self.find_conversation(p1, p2)
            assert conv is not None

        now = datetime.now(timezone.utc)
        for uid in (p1, p2):
            p_stmt = (
                pg_insert(ChatParticipant)
                .values(
                    conversation_id=conv.id,
                    user_id=uid,
                    unread_count=0,
                    is_archived=False,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(index_elements=["conversation_id", "user_id"])
            )
            await self.session.execute(p_stmt)

        return conv

    async def insert_message(
        self,
        sender_id: UUID,
        receiver_id: UUID,
        body: str | None = None,
        media_url: str | None = None,
        message_type: str = "text",
        client_message_id: str | None = None,
        booking_id: UUID | None = None,
    ) -> ChatMessageDomain:
        conv = await self.get_or_create_conversation(sender_id, receiver_id, booking_id=booking_id)

        if client_message_id:
            existing = (
                await self.session.execute(
                    select(ChatMessage).where(
                        ChatMessage.conversation_id == conv.id,
                        ChatMessage.sender_id == sender_id,
                        ChatMessage.client_message_id == client_message_id,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return self.to_message_domain(existing, receiver_id=receiver_id)

        now = datetime.now(timezone.utc)
        msg_uuid = _parse_uuid(client_message_id) if client_message_id else None
        msg = ChatMessage(
            id=msg_uuid or uuid4(),
            conversation_id=conv.id,
            sender_id=sender_id,
            client_message_id=client_message_id,
            message_type=message_type,
            body=body,
            media_url=media_url,
            created_at=now,
            updated_at=now,
        )
        self.session.add(msg)
        await self.session.flush()

        conv.last_message_id = msg.id
        conv.last_message_preview = _preview_text(body, media_url)
        conv.last_message_type = message_type
        conv.last_media_url = media_url
        conv.last_sender_id = sender_id
        conv.last_message_at = msg.created_at
        conv.updated_at = now
        if booking_id is not None and conv.booking_id is None:
            conv.booking_id = booking_id

        await self.session.execute(
            update(ChatParticipant)
            .where(
                ChatParticipant.conversation_id == conv.id,
                ChatParticipant.user_id == receiver_id,
            )
            .values(
                unread_count=ChatParticipant.unread_count + 1,
                updated_at=now,
            )
        )

        await self.session.commit()
        await self.session.refresh(msg)
        return self.to_message_domain(msg, receiver_id=receiver_id)

    async def list_messages(
        self,
        user_id: UUID,
        peer_id: UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ChatMessageDomain]:
        conv = await self.find_conversation(user_id, peer_id)
        if conv is None:
            return []

        participant = (
            await self.session.execute(
                select(ChatParticipant).where(
                    ChatParticipant.conversation_id == conv.id,
                    ChatParticipant.user_id == user_id,
                )
            )
        ).scalar_one_or_none()

        stmt = select(ChatMessage).where(
            ChatMessage.conversation_id == conv.id,
            ChatMessage.deleted_at.is_(None),
        )
        if participant is not None and participant.cleared_at is not None:
            stmt = stmt.where(ChatMessage.created_at > participant.cleared_at)

        stmt = stmt.order_by(ChatMessage.created_at.asc()).limit(limit).offset(offset)
        rows = (await self.session.execute(stmt)).scalars().all()
        return [
            self.to_message_domain(
                m,
                receiver_id=peer_id if m.sender_id == user_id else user_id,
            )
            for m in rows
        ]

    async def list_inbox(
        self,
        user_id: UUID,
        *,
        include_archived: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ChatInboxDomain]:
        stmt = (
            select(ChatParticipant, ChatConversation)
            .join(ChatConversation, ChatConversation.id == ChatParticipant.conversation_id)
            .where(
                ChatParticipant.user_id == user_id,
                ChatConversation.last_message_at.is_not(None),
                or_(
                    ChatParticipant.cleared_at.is_(None),
                    ChatConversation.last_message_at > ChatParticipant.cleared_at,
                ),
            )
        )
        if not include_archived:
            stmt = stmt.where(ChatParticipant.is_archived.is_(False))

        stmt = (
            stmt.order_by(ChatConversation.last_message_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).all()
        if not rows:
            return []

        peer_ids = [
            conv.participant_two_id if conv.participant_one_id == user_id else conv.participant_one_id
            for _, conv in rows
        ]
        profiles = await self.get_peer_profiles(peer_ids)

        items: list[ChatInboxDomain] = []
        for participant, conv in rows:
            peer_id = (
                conv.participant_two_id
                if conv.participant_one_id == user_id
                else conv.participant_one_id
            )
            peer_name, peer_image = profiles.get(peer_id, (None, None))
            sender_id = conv.last_sender_id
            receiver_id = (
                (peer_id if sender_id == user_id else user_id)
                if sender_id is not None
                else None
            )
            items.append(
                ChatInboxDomain(
                    conversation_id=conv.id,
                    peer_id=peer_id,
                    sender_id=sender_id,
                    receiver_id=receiver_id,
                    last_message=conv.last_message_preview,
                    media_url=conv.last_media_url,
                    message_type=conv.last_message_type or "text",
                    last_message_at=conv.last_message_at,
                    unread_count=participant.unread_count,
                    seen=participant.unread_count == 0,
                    is_archived=participant.is_archived,
                    booking_id=conv.booking_id,
                    peer_name=peer_name,
                    peer_image=peer_image,
                )
            )
        return items

    async def mark_messages_seen(self, user_id: UUID, peer_id: UUID) -> int:
        conv = await self.find_conversation(user_id, peer_id)
        if conv is None:
            return 0

        now = datetime.now(timezone.utc)
        msg_res = await self.session.execute(
            update(ChatMessage)
            .where(
                ChatMessage.conversation_id == conv.id,
                ChatMessage.sender_id == peer_id,
                ChatMessage.read_at.is_(None),
                ChatMessage.deleted_at.is_(None),
            )
            .values(read_at=now, updated_at=now)
        )
        await self.session.execute(
            update(ChatParticipant)
            .where(
                ChatParticipant.conversation_id == conv.id,
                ChatParticipant.user_id == user_id,
            )
            .values(unread_count=0, last_read_at=now, updated_at=now)
        )
        await self.session.commit()
        return int(msg_res.rowcount or 0)

    async def count_unread_messages(self, user_id: UUID) -> int:
        stmt = select(func.coalesce(func.sum(ChatParticipant.unread_count), 0)).where(
            ChatParticipant.user_id == user_id
        )
        res = await self.session.execute(stmt)
        return int(res.scalar_one() or 0)

    async def set_archived(self, user_id: UUID, peer_id: UUID, archived: bool) -> bool:
        conv = await self.find_conversation(user_id, peer_id)
        if conv is None:
            raise EntityNotFoundError("Conversation", str(peer_id))

        now = datetime.now(timezone.utc)
        res = await self.session.execute(
            update(ChatParticipant)
            .where(
                ChatParticipant.conversation_id == conv.id,
                ChatParticipant.user_id == user_id,
            )
            .values(is_archived=archived, updated_at=now)
        )
        await self.session.commit()
        return bool(res.rowcount and res.rowcount > 0)

    async def _get_owned_message(
        self,
        user_id: UUID,
        peer_id: UUID,
        chat_id: str,
        *,
        action: str,
    ) -> tuple[ChatConversation, ChatMessage]:
        """Fetch an active message in the conversation and verify sender ownership."""
        conv = await self.find_conversation(user_id, peer_id)
        if conv is None:
            raise EntityNotFoundError("Message", chat_id)

        msg_uuid = _parse_uuid(chat_id)
        if msg_uuid is not None:
            stmt = select(ChatMessage).where(
                ChatMessage.conversation_id == conv.id,
                or_(ChatMessage.id == msg_uuid, ChatMessage.client_message_id == chat_id),
                ChatMessage.deleted_at.is_(None),
            )
        else:
            stmt = select(ChatMessage).where(
                ChatMessage.conversation_id == conv.id,
                ChatMessage.client_message_id == chat_id,
                ChatMessage.deleted_at.is_(None),
            )

        msg = (await self.session.execute(stmt)).scalar_one_or_none()
        if msg is None:
            raise EntityNotFoundError("Message", chat_id)
        if msg.sender_id != user_id:
            raise PermissionDeniedError(f"You can only {action} your own messages.")
        return conv, msg

    async def edit_message(
        self,
        user_id: UUID,
        peer_id: UUID,
        chat_id: str,
        body: str,
    ) -> ChatMessageDomain:
        """Edit the body of a message sent by `user_id` and sync conversation preview."""
        conv, msg = await self._get_owned_message(user_id, peer_id, chat_id, action="edit")

        now = datetime.now(timezone.utc)
        msg.body = body
        msg.updated_at = now
        if conv.last_message_id == msg.id:
            conv.last_message_preview = _preview_text(msg.body, msg.media_url)
            conv.updated_at = now

        await self.session.commit()
        await self.session.refresh(msg)
        return self.to_message_domain(msg, receiver_id=peer_id)

    async def delete_message(
        self,
        user_id: UUID,
        peer_id: UUID,
        chat_id: str,
    ) -> tuple[UUID, UUID, UUID]:
        """Soft-delete a message sent by `user_id` and sync conversation preview."""
        conv, msg = await self._get_owned_message(user_id, peer_id, chat_id, action="delete")

        now = datetime.now(timezone.utc)
        was_unread = msg.read_at is None
        msg.deleted_at = now
        msg.updated_at = now
        await self.session.flush()

        if was_unread:
            await self.session.execute(
                update(ChatParticipant)
                .where(
                    ChatParticipant.conversation_id == conv.id,
                    ChatParticipant.user_id == peer_id,
                    ChatParticipant.unread_count > 0,
                )
                .values(unread_count=ChatParticipant.unread_count - 1, updated_at=now)
            )

        latest = (
            await self.session.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.conversation_id == conv.id,
                    ChatMessage.deleted_at.is_(None),
                )
                .order_by(ChatMessage.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        if latest is not None:
            conv.last_message_id = latest.id
            conv.last_message_preview = _preview_text(latest.body, latest.media_url)
            conv.last_message_type = latest.message_type
            conv.last_media_url = latest.media_url
            conv.last_sender_id = latest.sender_id
            conv.last_message_at = latest.created_at
        else:
            conv.last_message_id = None
            conv.last_message_preview = None
            conv.last_message_type = None
            conv.last_media_url = None
            conv.last_sender_id = None
            conv.last_message_at = None
        conv.updated_at = now

        await self.session.commit()
        return msg.id, conv.id, peer_id

    async def clear_conversation(self, user_id: UUID, peer_id: UUID) -> int:
        """Mark conversation cleared for `user_id` only without affecting peer's view."""
        conv = await self.find_conversation(user_id, peer_id)
        if conv is None:
            return 0

        participant = (
            await self.session.execute(
                select(ChatParticipant).where(
                    ChatParticipant.conversation_id == conv.id,
                    ChatParticipant.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if participant is None:
            return 0

        count_stmt = select(func.count(ChatMessage.id)).where(
            ChatMessage.conversation_id == conv.id,
            ChatMessage.deleted_at.is_(None),
        )
        if participant.cleared_at is not None:
            count_stmt = count_stmt.where(ChatMessage.created_at > participant.cleared_at)
        visible_count = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        now = datetime.now(timezone.utc)
        participant.cleared_at = now
        participant.unread_count = 0
        participant.last_read_at = now
        participant.updated_at = now

        await self.session.commit()
        return visible_count
