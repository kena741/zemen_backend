"""Unit tests for normalized ChatService, RealtimeManager, and WebSocket hub."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api import create_app
from app.core.auth.jwt import create_access_token
from app.core.realtime.manager import RealtimeManager, get_realtime_manager
from app.core.services.chat_service import ChatService
from app.domain.chat import ChatMessageDomain
from app.domain.exceptions import EntityNotFoundError, ValidationError


def test_chat_routes_require_auth():
    client = TestClient(create_app())
    peer = str(uuid4())
    assert client.get("/api/v1/chats/unread/count").status_code == 401
    assert client.get("/api/v1/chats/inbox").status_code == 401
    assert client.get(f"/api/v1/chats/{peer}/messages").status_code == 401
    assert client.post(f"/api/v1/chats/{peer}/messages", json={"message": "hi"}).status_code == 401
    assert client.post(f"/api/v1/chats/{peer}/seen").status_code == 401
    assert client.post(f"/api/v1/chats/{peer}/archive", json={"archive": True}).status_code == 401
    assert client.patch(f"/api/v1/chats/{peer}/messages/{uuid4()}", json={"message": "edit"}).status_code == 401
    assert client.delete(f"/api/v1/chats/{peer}").status_code == 401


def _make_chat_service(*, peer_uid, online: bool = False, tokens: list[str] | None = None):
    msg_domain = ChatMessageDomain(
        id=uuid4(),
        conversation_id=uuid4(),
        sender_id=uuid4(),
        receiver_id=peer_uid,
        message_type="text",
        body="hello",
        seen=False,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    repo = SimpleNamespace(
        resolve_user_id=AsyncMock(return_value=peer_uid),
        insert_message=AsyncMock(return_value=msg_domain),
        get_user_fcm_tokens=AsyncMock(return_value=tokens or []),
        mark_messages_seen=AsyncMock(return_value=2),
        edit_message=AsyncMock(
            return_value=ChatMessageDomain(
                id=msg_domain.id,
                conversation_id=msg_domain.conversation_id,
                sender_id=msg_domain.sender_id,
                receiver_id=peer_uid,
                message_type="text",
                body="edited hello",
                seen=False,
                created_at=msg_domain.created_at,
                updated_at=datetime.now(timezone.utc),
            )
        ),
        delete_message=AsyncMock(return_value=(msg_domain.id, msg_domain.conversation_id, peer_uid)),
    )
    realtime = SimpleNamespace(
        is_online=lambda _uid: online,
        send_to_users=AsyncMock(return_value=1),
    )
    fcm = SimpleNamespace(
        send_multicast=AsyncMock(return_value=1),
        send_to_token=AsyncMock(return_value={"sent": True}),
    )
    return ChatService(repo, realtime=realtime, fcm_service=fcm), repo, realtime, fcm


def test_send_message_broadcasts_realtime_and_falls_back_to_fcm_when_offline():
    sender_uid = uuid4()
    peer_uid = uuid4()
    svc, repo, realtime, fcm = _make_chat_service(
        peer_uid=peer_uid, online=False, tokens=["fcm-tok-1"]
    )

    msg = asyncio.run(
        svc.send_message(
            sender_id=sender_uid,
            receiver_id=str(peer_uid),
            message="hello",
            msg_type="text",
            chat_id="c1",
        )
    )
    assert msg.body == "hello"
    repo.insert_message.assert_awaited_once()
    realtime.send_to_users.assert_awaited_once()
    assert realtime.send_to_users.await_args.args[1] == "chat.message.created"
    fcm.send_multicast.assert_awaited_once()


def test_send_message_skips_fcm_when_peer_online_on_ws():
    sender_uid = uuid4()
    peer_uid = uuid4()
    svc, _, realtime, fcm = _make_chat_service(
        peer_uid=peer_uid, online=True, tokens=["fcm-tok-1"]
    )

    asyncio.run(
        svc.send_message(
            sender_id=sender_uid,
            receiver_id=str(peer_uid),
            message="hello",
        )
    )
    realtime.send_to_users.assert_awaited_once()
    fcm.send_multicast.assert_not_awaited()


def test_send_message_validation_guards():
    sender_uid = uuid4()
    svc, _, _, _ = _make_chat_service(peer_uid=sender_uid)

    # Self-message
    with pytest.raises(ValidationError):
        asyncio.run(svc.send_message(sender_id=sender_uid, receiver_id=str(sender_uid), message="hi"))

    # Empty message & media
    with pytest.raises(ValidationError):
        asyncio.run(svc.send_message(sender_id=sender_uid, receiver_id=str(uuid4()), message="  ", media_url=""))

    # Invalid type
    with pytest.raises(ValidationError):
        asyncio.run(
            svc.send_message(sender_id=sender_uid, receiver_id=str(uuid4()), message="hi", msg_type="sticker")
        )

    # Unknown peer
    svc_missing, _, _, _ = _make_chat_service(peer_uid=None)
    with pytest.raises(EntityNotFoundError):
        asyncio.run(svc_missing.send_message(sender_id=sender_uid, receiver_id=str(uuid4()), message="hi"))


def test_mark_seen_and_delete_broadcast_realtime():
    user_id = uuid4()
    peer_id = uuid4()
    svc, _, realtime, _ = _make_chat_service(peer_uid=peer_id, online=True)

    count = asyncio.run(svc.mark_seen(user_id=user_id, peer_id=str(peer_id)))
    assert count == 2
    assert realtime.send_to_users.await_args.args[1] == "chat.messages.seen"

    deleted = asyncio.run(svc.delete_message(user_id=user_id, peer_id=str(peer_id), chat_id="m1"))
    assert deleted is True
    assert realtime.send_to_users.await_args.args[1] == "chat.message.deleted"


def test_edit_message_validation_and_broadcast_realtime():
    user_id = uuid4()
    peer_id = uuid4()
    svc, repo, realtime, _ = _make_chat_service(peer_uid=peer_id, online=True)

    with pytest.raises(ValidationError):
        asyncio.run(svc.edit_message(user_id=user_id, peer_id=str(peer_id), chat_id="m1", message="   "))

    with pytest.raises(ValidationError):
        asyncio.run(svc.edit_message(user_id=user_id, peer_id=str(peer_id), chat_id="  ", message="hi"))

    svc_self, _, _, _ = _make_chat_service(peer_uid=user_id)
    with pytest.raises(ValidationError):
        asyncio.run(svc_self.edit_message(user_id=user_id, peer_id=str(user_id), chat_id="m1", message="hi"))

    updated = asyncio.run(
        svc.edit_message(user_id=user_id, peer_id=str(peer_id), chat_id="m1", message="edited hello")
    )
    assert updated.body == "edited hello"
    repo.edit_message.assert_awaited_once_with(
        user_id=user_id,
        peer_id=peer_id,
        chat_id="m1",
        body="edited hello",
    )
    assert realtime.send_to_users.await_args.args[1] == "chat.message.updated"
    assert realtime.send_to_users.await_args.args[2]["body"] == "edited hello"


def test_ws_rejects_missing_or_invalid_token():
    client = TestClient(create_app())
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/ws"):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/ws?token=invalid.jwt.token"):
            pass


def test_ws_connect_ping_and_live_broadcast():
    app = create_app()
    uid = uuid4()
    token = create_access_token(user_id=uid, email="ws@example.com")
    client = TestClient(app)
    manager: RealtimeManager = get_realtime_manager()

    with client.websocket_connect(f"/api/v1/ws?token={token}") as ws:
        hello = ws.receive_json()
        assert hello["event"] == "connected"
        assert hello["data"]["userId"] == str(uid)
        assert manager.is_online(uid)

        ws.send_json({"event": "ping"})
        pong = ws.receive_json()
        assert pong["event"] == "pong"

        asyncio.run(
            manager.send_to_user(uid, "notification.created", {"title": "Live Test"})
        )
        pushed = ws.receive_json()
        assert pushed["event"] == "notification.created"
        assert pushed["data"]["title"] == "Live Test"

    assert not manager.is_online(uid)
