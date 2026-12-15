from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.chat_service import ChatService
from app.domain.chat import ChatInboxDomain, ChatMessageDomain
from app.domain.exceptions import ValidationError


@pytest.fixture
def mock_chat_repo():
    repo = AsyncMock()
    repo.get_user_fcm_tokens.return_value = []
    return repo


@pytest.fixture
def mock_realtime():
    rt = SimpleNamespace(
        is_online=lambda _uid: False,
        send_to_users=AsyncMock(return_value=1),
    )
    return rt


@pytest.fixture
def mock_fcm():
    return SimpleNamespace(
        send_multicast=AsyncMock(return_value=1),
        send_to_token=AsyncMock(return_value={"sent": True}),
    )


@pytest.fixture
def chat_service(mock_chat_repo, mock_realtime, mock_fcm):
    return ChatService(mock_chat_repo, realtime=mock_realtime, fcm_service=mock_fcm)


@pytest.mark.asyncio
async def test_send_message_validation(chat_service, mock_chat_repo):
    u1 = uuid4()
    mock_chat_repo.resolve_user_id.return_value = u1

    # Empty message and media
    with pytest.raises(ValidationError, match="Message text or mediaUrl must be provided"):
        await chat_service.send_message(sender_id=u1, receiver_id=str(uuid4()), message="", media_url="")

    # Message to self
    with pytest.raises(ValidationError, match="Cannot send message to yourself"):
        await chat_service.send_message(sender_id=u1, receiver_id=str(u1), message="Hello")


@pytest.mark.asyncio
async def test_send_message_success(chat_service, mock_chat_repo):
    now = datetime.now(timezone.utc)
    u1 = uuid4()
    u2 = uuid4()
    msg_id = uuid4()
    conv_id = uuid4()
    mock_chat_repo.resolve_user_id.return_value = u2
    mock_chat_repo.insert_message.return_value = ChatMessageDomain(
        id=msg_id,
        conversation_id=conv_id,
        sender_id=u1,
        receiver_id=u2,
        body="Hello there",
        media_url=None,
        seen=False,
        message_type="text",
        created_at=now,
        updated_at=now,
    )

    result = await chat_service.send_message(
        sender_id=u1,
        receiver_id=str(u2),
        message="Hello there",
    )

    assert result.id == msg_id
    assert result.chat_id == str(msg_id)
    assert result.message == "Hello there"
    mock_chat_repo.insert_message.assert_awaited_once_with(
        sender_id=u1,
        receiver_id=u2,
        body="Hello there",
        media_url=None,
        message_type="text",
        client_message_id=None,
        booking_id=None,
    )


@pytest.mark.asyncio
async def test_list_conversation(chat_service, mock_chat_repo):
    now = datetime.now(timezone.utc)
    u1 = uuid4()
    u2 = uuid4()
    msg_id = uuid4()
    conv_id = uuid4()
    mock_chat_repo.resolve_user_id.return_value = u2
    mock_chat_repo.list_messages.return_value = [
        ChatMessageDomain(
            id=msg_id,
            conversation_id=conv_id,
            sender_id=u1,
            receiver_id=u2,
            body="Hi",
            created_at=now,
            updated_at=now,
        )
    ]

    messages = await chat_service.list_conversation(u1, str(u2), limit=20, offset=0)
    assert len(messages) == 1
    assert messages[0].id == msg_id
    mock_chat_repo.list_messages.assert_awaited_once_with(
        user_id=u1, peer_id=u2, limit=20, offset=0
    )


@pytest.mark.asyncio
async def test_list_inbox(chat_service, mock_chat_repo):
    now = datetime.now(timezone.utc)
    u1 = uuid4()
    u2 = uuid4()
    conv_id = uuid4()
    mock_chat_repo.list_inbox.return_value = [
        ChatInboxDomain(
            conversation_id=conv_id,
            peer_id=u2,
            sender_id=u1,
            receiver_id=u2,
            last_message="Hi",
            last_message_at=now,
        )
    ]

    inbox = await chat_service.list_inbox(u1)
    assert len(inbox) == 1
    assert inbox[0].id == conv_id
    mock_chat_repo.list_inbox.assert_awaited_once_with(
        user_id=u1, include_archived=False, limit=50, offset=0
    )


@pytest.mark.asyncio
async def test_mark_seen(chat_service, mock_chat_repo):
    u1 = uuid4()
    u2 = uuid4()
    mock_chat_repo.resolve_user_id.return_value = u2
    mock_chat_repo.mark_messages_seen.return_value = 3
    count = await chat_service.mark_seen(u1, str(u2))
    assert count == 3
    mock_chat_repo.mark_messages_seen.assert_awaited_once_with(user_id=u1, peer_id=u2)


@pytest.mark.asyncio
async def test_unread_count(chat_service, mock_chat_repo):
    u1 = uuid4()
    mock_chat_repo.count_unread_messages.return_value = 5
    cnt = await chat_service.get_unread_count(u1)
    assert cnt == 5
    mock_chat_repo.count_unread_messages.assert_awaited_once_with(user_id=u1)


@pytest.mark.asyncio
async def test_delete_message(chat_service, mock_chat_repo):
    u1 = uuid4()
    u2 = uuid4()
    msg_id = uuid4()
    conv_id = uuid4()
    mock_chat_repo.resolve_user_id.return_value = u2
    mock_chat_repo.delete_message.return_value = (msg_id, conv_id, u2)
    deleted = await chat_service.delete_message(u1, str(u2), str(msg_id))
    assert deleted is True
    mock_chat_repo.delete_message.assert_awaited_once_with(
        user_id=u1, peer_id=u2, chat_id=str(msg_id)
    )


@pytest.mark.asyncio
async def test_clear_conversation(chat_service, mock_chat_repo):
    u1 = uuid4()
    u2 = uuid4()
    mock_chat_repo.resolve_user_id.return_value = u2
    mock_chat_repo.clear_conversation.return_value = 10
    cnt = await chat_service.clear_conversation(u1, str(u2))
    assert cnt == 10
    mock_chat_repo.clear_conversation.assert_awaited_once_with(
        user_id=u1, peer_id=u2
    )
