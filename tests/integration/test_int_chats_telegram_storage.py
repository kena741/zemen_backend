"""Integration tests for Chats, Telegram, and Storage/Media endpoints.

Covers:
  - Chats:
    - GET    /api/v1/chats/unread/count
    - GET    /api/v1/chats/inbox
    - POST   /api/v1/chats/send
    - GET    /api/v1/chats/{peer_id}/messages
    - POST   /api/v1/chats/{peer_id}/seen
    - DELETE /api/v1/chats/{peer_id}
  - Telegram:
    - POST   /api/v1/telegram/webhook (403 forbidden on missing/bad secret, 200 on valid)
    - GET    /api/v1/telegram/chats
    - GET    /api/v1/telegram/chats/{chat_id}
    - GET    /api/v1/telegram/stats/{chat_id}/leaderboard
  - Storage:
    - POST   /api/v1/storage/upload
    - DELETE /api/v1/storage/delete
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.config import settings


# ===========================================================================
# Chats Endpoints
# ===========================================================================


@pytest.mark.asyncio
async def test_chats_unread_count_unauthenticated_401(client: AsyncClient):
    """GET /api/v1/chats/unread/count without auth returns 401."""
    resp = await client.get("/api/v1/chats/unread/count")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_chats_unread_count_authenticated_200(customer_client):
    """GET /api/v1/chats/unread/count returns unread count."""
    client, cust = customer_client
    resp = await client.get("/api/v1/chats/unread/count")
    assert resp.status_code == 200
    assert "unreadCount" in resp.json()


@pytest.mark.asyncio
async def test_chats_inbox_empty_200(customer_client):
    """GET /api/v1/chats/inbox returns paginated inbox list."""
    client, cust = customer_client
    resp = await client.get("/api/v1/chats/inbox")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert isinstance(data["items"], list)


@pytest.mark.asyncio
async def test_chats_full_conversation_lifecycle(
    client: AsyncClient,
    seed_customer,
    seed_provider,
):
    """Customer sends a message to provider, lists messages, marks seen, clears conversation."""
    cust, _, _, c_token = await seed_customer()
    prov, _, _, p_token = await seed_provider()
    c_headers = {"Authorization": f"Bearer {c_token}"}
    p_headers = {"Authorization": f"Bearer {p_token}"}

    receiver_id = str(prov.id)

    # 1. Customer sends message (using provider profile ID)
    send_payload = {
        "receiverId": receiver_id,
        "message": "Hello, are you available tomorrow?",
        "type": "text",
        "chatID": "client-msg-1",
    }
    resp = await client.post("/api/v1/chats/send", json=send_payload, headers=c_headers)
    assert resp.status_code == 201
    msg_data = resp.json()
    assert msg_data["message"] == "Hello, are you available tomorrow?"
    assert msg_data["clientMessageId"] == "client-msg-1"

    # Idempotent retry with same client chatID returns existing message
    retry = await client.post("/api/v1/chats/send", json=send_payload, headers=c_headers)
    assert retry.status_code == 201
    assert retry.json()["id"] == msg_data["id"]

    # 2. Provider sees unread count = 1 and peer metadata in inbox
    cnt_resp = await client.get("/api/v1/chats/unread/count", headers=p_headers)
    assert cnt_resp.status_code == 200
    assert cnt_resp.json()["unreadCount"] == 1

    inbox_resp = await client.get("/api/v1/chats/inbox", headers=p_headers)
    assert inbox_resp.status_code == 200
    inbox_items = inbox_resp.json()["items"]
    assert len(inbox_items) == 1
    assert inbox_items[0]["unreadCount"] == 1
    assert inbox_items[0]["peerName"] is not None

    # 3. Provider lists conversation messages with customer
    resp = await client.get(f"/api/v1/chats/{cust.id}/messages", headers=p_headers)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(m["message"] == "Hello, are you available tomorrow?" for m in items)

    # 4. Provider marks conversation as seen -> unread resets to 0
    resp = await client.post(f"/api/v1/chats/{cust.id}/seen", headers=p_headers)
    assert resp.status_code == 200
    assert resp.json()["count"] == 1
    cnt_after = await client.get("/api/v1/chats/unread/count", headers=p_headers)
    assert cnt_after.json()["unreadCount"] == 0

    # 5. Per-user archive hides inbox only for customer, not provider
    arch_resp = await client.post(
        f"/api/v1/chats/{receiver_id}/archive",
        json={"archive": True},
        headers=c_headers,
    )
    assert arch_resp.status_code == 200
    c_inbox = await client.get("/api/v1/chats/inbox", headers=c_headers)
    assert c_inbox.json()["items"] == []
    p_inbox = await client.get("/api/v1/chats/inbox", headers=p_headers)
    assert len(p_inbox.json()["items"]) == 1

    # 6. Provider cannot edit or delete customer's message (403), customer can edit
    forbidden_edit = await client.patch(
        f"/api/v1/chats/{cust.id}/messages/{msg_data['id']}",
        json={"message": "Hacked edit"},
        headers=p_headers,
    )
    assert forbidden_edit.status_code == 403

    edit_resp = await client.patch(
        f"/api/v1/chats/{receiver_id}/messages/{msg_data['id']}",
        json={"message": "Hello, are you free tomorrow morning?"},
        headers=c_headers,
    )
    assert edit_resp.status_code == 200
    edited_data = edit_resp.json()
    assert edited_data["id"] == msg_data["id"]
    assert edited_data["message"] == "Hello, are you free tomorrow morning?"
    assert edited_data["body"] == "Hello, are you free tomorrow morning?"
    assert edited_data["updatedAt"] is not None

    p_inbox_edited = await client.get("/api/v1/chats/inbox", headers=p_headers)
    assert p_inbox_edited.json()["items"][0]["lastMessage"] == "Hello, are you free tomorrow morning?"

    forbidden_del = await client.delete(
        f"/api/v1/chats/{cust.id}/messages/{msg_data['id']}", headers=p_headers
    )
    assert forbidden_del.status_code == 403

    # 7. Customer clears conversation -> hidden for customer, still visible for provider
    resp = await client.delete(f"/api/v1/chats/{receiver_id}", headers=c_headers)
    assert resp.status_code == 200
    assert resp.json()["count"] == 1

    c_msgs_after = await client.get(f"/api/v1/chats/{receiver_id}/messages", headers=c_headers)
    assert c_msgs_after.json()["items"] == []
    p_msgs_after = await client.get(f"/api/v1/chats/{cust.id}/messages", headers=p_headers)
    assert len(p_msgs_after.json()["items"]) == 1


# ===========================================================================
# Telegram Endpoints
# ===========================================================================


@pytest.mark.asyncio
async def test_telegram_webhook_missing_secret_403(client: AsyncClient, monkeypatch):
    """POST /api/v1/telegram/webhook without secret header returns 403 when secret is set."""
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", "test-secret-token")
    resp = await client.post("/api/v1/telegram/webhook", json={"update_id": 9999})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_telegram_webhook_valid_secret_200(client: AsyncClient, monkeypatch):
    """POST /api/v1/telegram/webhook with valid secret header returns 200."""
    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", "test-secret-token")
    headers = {"X-Telegram-Bot-Api-Secret-Token": "test-secret-token"}
    payload = {"update_id": 10001}
    resp = await client.post("/api/v1/telegram/webhook", json=payload, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


@pytest.mark.asyncio
async def test_telegram_chats_list_200(client: AsyncClient):
    """GET /api/v1/telegram/chats returns list of tracked Telegram chats."""
    resp = await client.get("/api/v1/telegram/chats")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_telegram_chat_not_found_404(client: AsyncClient):
    """GET /api/v1/telegram/chats/{chat_id} for unknown chat returns 404."""
    resp = await client.get("/api/v1/telegram/chats/-999999999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_telegram_leaderboard_200(client: AsyncClient):
    """GET /api/v1/telegram/stats/{chat_id}/leaderboard returns list."""
    resp = await client.get("/api/v1/telegram/stats/-1001234567/leaderboard")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


# ===========================================================================
# Storage Endpoints
# ===========================================================================


@pytest.mark.asyncio
async def test_storage_upload_requires_auth(client: AsyncClient):
    files = {"file": ("test.png", b"\x89PNG\r\n\x1a\nfakeimagecontent", "image/png")}
    resp = await client.post("/api/v1/storage/upload", files=files)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_storage_upload_and_delete(customer_client):
    """POST /api/v1/storage/upload and DELETE /api/v1/storage/delete with mocked GCS."""
    client, _ = customer_client
    with patch(
        "app.core.storage.gcs.GCSStorageService.upload_bytes_async",
        new_callable=AsyncMock,
        return_value="https://storage.googleapis.com/test-bucket/media/sample.png",
    ), patch(
        "app.core.storage.gcs.GCSStorageService.delete_by_public_url_async",
        new_callable=AsyncMock,
        return_value=True,
    ):
        files = {"file": ("test.png", b"\x89PNG\r\n\x1a\nfakeimagecontent", "image/png")}
        resp = await client.post("/api/v1/storage/upload", files=files)
        assert resp.status_code == 201
        data = resp.json()
        assert "url" in data
        assert "storage.googleapis.com" in data["url"]

        del_resp = await client.delete(
            "/api/v1/storage/delete",
            params={"url": data["url"]},
        )
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True
