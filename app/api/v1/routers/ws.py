"""Authenticated WebSocket endpoint for realtime chat and notifications."""

from __future__ import annotations

from contextlib import aclosing
from datetime import datetime, timezone
import logging
from uuid import UUID

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app.core.auth.jwt import decode_token
from app.core.realtime.manager import get_realtime_manager
from app.persistence.repositories.chat_repo import ChatRepository
from app.persistence.sqlalchemy.deps import get_db

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Realtime"])


def _extract_ws_token(websocket: WebSocket, token: str | None) -> str | None:
    if token and token.strip():
        return token.strip()
    auth_header = websocket.headers.get("authorization") or websocket.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


@router.websocket("/ws")
async def realtime_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    raw_token = _extract_ws_token(websocket, token)
    if not raw_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing token")
        return

    try:
        claims = decode_token(raw_token)
        user_id = UUID(str(claims["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token")
        return

    manager = get_realtime_manager()
    await manager.connect(user_id, websocket)
    await websocket.send_json(
        {
            "event": "connected",
            "data": {"userId": str(user_id)},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )

    try:
        while True:
            payload = await websocket.receive_json()
            if not isinstance(payload, dict):
                continue
            event = str(payload.get("event") or "").strip()
            if event == "ping":
                await websocket.send_json(
                    {
                        "event": "pong",
                        "data": {},
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )
            elif event == "chat.typing":
                data = payload.get("data") or {}
                peer_raw = data.get("peerId")
                if not peer_raw:
                    continue
                is_typing = bool(data.get("isTyping", True))
                db_provider = websocket.app.dependency_overrides.get(get_db, get_db)
                peer_uid: UUID | None = None
                async with aclosing(db_provider()) as gen:
                    session = await anext(gen, None)
                    if session is not None:
                        peer_uid = await ChatRepository(session).resolve_user_id(str(peer_raw))
                if peer_uid and peer_uid != user_id:
                    await manager.send_to_user(
                        peer_uid,
                        "chat.typing",
                        {"peerId": str(user_id), "isTyping": is_typing},
                    )
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WebSocket error for user %s: %s", user_id, exc)
    finally:
        await manager.disconnect(user_id, websocket)
