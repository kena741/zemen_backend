"""In-process WebSocket ConnectionManager keyed by canonical user_id."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
import logging
from typing import Any, Iterable
from uuid import UUID

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class RealtimeManager:
    """Tracks active WebSocket connections per user_id and broadcasts JSON events."""

    def __init__(self) -> None:
        self._connections: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, user_id: UUID, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[user_id].add(websocket)

    async def disconnect(self, user_id: UUID, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._connections.get(user_id)
            if not sockets:
                return
            sockets.discard(websocket)
            if not sockets:
                self._connections.pop(user_id, None)

    def is_online(self, user_id: UUID) -> bool:
        return bool(self._connections.get(user_id))

    def active_connection_count(self, user_id: UUID | None = None) -> int:
        if user_id is not None:
            return len(self._connections.get(user_id, ()))
        return sum(len(sockets) for sockets in self._connections.values())

    async def send_to_user(
        self,
        user_id: UUID,
        event: str,
        data: dict[str, Any],
    ) -> int:
        """Broadcast an event envelope to all active sockets for `user_id`."""
        async with self._lock:
            sockets = list(self._connections.get(user_id, ()))
        if not sockets:
            return 0

        envelope = {
            "event": event,
            "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        delivered = 0
        dead: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(envelope)
                delivered += 1
            except Exception as exc:
                logger.debug("WebSocket send failed for user %s: %s", user_id, exc)
                dead.append(ws)

        if dead:
            async with self._lock:
                current = self._connections.get(user_id)
                if current:
                    for ws in dead:
                        current.discard(ws)
                    if not current:
                        self._connections.pop(user_id, None)

        return delivered

    async def send_to_users(
        self,
        user_ids: Iterable[UUID],
        event: str,
        data: dict[str, Any],
    ) -> int:
        total = 0
        for uid in dict.fromkeys(user_ids):
            total += await self.send_to_user(uid, event, data)
        return total


_realtime_manager: RealtimeManager | None = None


def get_realtime_manager() -> RealtimeManager:
    global _realtime_manager
    if _realtime_manager is None:
        _realtime_manager = RealtimeManager()
    return _realtime_manager
