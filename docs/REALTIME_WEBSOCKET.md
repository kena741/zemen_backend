# Realtime WebSocket Guide (Chat & Notifications)

This document describes the backend WebSocket endpoint (`WS /api/v1/ws`) for frontend web and mobile clients.

---

## 1. Endpoint & Authentication

- **URL:** `wss://<api-host>/api/v1/ws?token=<ACCESS_TOKEN>` *(locally: `ws://localhost:8000/api/v1/ws?token=<ACCESS_TOKEN>`)*
- **Authentication options:**
  1. **Query parameter (recommended for Browser / Flutter):** `?token=<jwt_access_token>`
  2. **Header (for native clients that support custom WS headers):** `Authorization: Bearer <jwt_access_token>`
- **Auth failure behavior:** If the token is missing, invalid, or expired, the server closes the socket with WebSocket close code **`1008`** (`Policy Violation`) and reason `"Missing token"` or `"Invalid token"`.
  - Refresh the access token before reconnecting on code `1008` instead of immediately tight-looping.

---

## 2. Standard Event Envelope

All server-to-client (and client-to-server) JSON frames follow this envelope structure:

```json
{
  "event": "<event_name>",
  "data": {},
  "timestamp": "2026-12-15T01:30:00.000000+00:00"
}
```

---

## 3. Connection Lifecycle & Client → Server Events

### A. Connection Established (`connected`)
Sent immediately by the server after authentication succeeds:

```json
{
  "event": "connected",
  "data": {
    "userId": "550e8400-e29b-41d4-a716-446655440000"
  },
  "timestamp": "2026-12-15T01:30:00.000000+00:00"
}
```

### B. Heartbeat (`ping` → `pong`)
Send periodically (e.g., every 25–30 seconds) to keep proxies and load balancers from closing idle connections:

- **Client sends:**
  ```json
  { "event": "ping" }
  ```
- **Server replies:**
  ```json
  {
    "event": "pong",
    "data": {},
    "timestamp": "2026-12-15T01:30:30.000000+00:00"
  }
  ```

### C. Typing Indicator (`chat.typing`)
- **Client sends:**
  ```json
  {
    "event": "chat.typing",
    "data": {
      "peerId": "<peer_user_id_or_profile_id>",
      "isTyping": true
    }
  }
  ```
  - `peerId` accepts either a canonical `users.id` or a profile ID (`customer.id`, `provider.id`, or `handyman.id`).
  - `isTyping` defaults to `true` if omitted.
- **Peer receives:**
  ```json
  {
    "event": "chat.typing",
    "data": {
      "peerId": "<sender_canonical_user_id>",
      "isTyping": true
    },
    "timestamp": "2026-12-15T01:30:35.000000+00:00"
  }
  ```

---

## 4. Server → Client Events

> **Architecture note:** Mutations (sending messages, marking seen, deleting messages, marking notifications read/deleted) still go through the existing **HTTP REST endpoints**. Once committed to PostgreSQL, the backend broadcasts the corresponding WebSocket events to **all active sockets** for the affected `userId`(s), keeping multiple tabs/devices in sync.

### Chat Events

#### 1. `chat.message.created`
Broadcast to both sender and recipient when `POST /api/v1/chats/send` or `POST /api/v1/chats/{peer_id}/messages` succeeds:

```json
{
  "event": "chat.message.created",
  "data": {
    "id": "uuid",
    "chatID": "uuid",
    "conversationId": "uuid",
    "senderId": "uuid",
    "receiverId": "uuid",
    "clientMessageId": "optional-client-id-or-null",
    "message": "Hello!",
    "body": "Hello!",
    "mediaUrl": null,
    "type": "text",
    "seen": false,
    "readAt": null,
    "timestamp": "2026-12-15T01:30:00+00:00"
  },
  "timestamp": "2026-12-15T01:30:00.000000+00:00"
}
```
- **Offline fallback:** If the recipient has no active WebSocket connection, the backend automatically dispatches an FCM push notification to their registered device token(s).

#### 2. `chat.messages.seen`
Broadcast to both reader and peer when `POST /api/v1/chats/{peer_id}/seen` succeeds:

```json
{
  "event": "chat.messages.seen",
  "data": {
    "readerId": "uuid",
    "peerId": "uuid",
    "count": 3
  },
  "timestamp": "2026-12-15T01:31:00.000000+00:00"
}
```

#### 3. `chat.message.deleted`
Broadcast to both participants when `DELETE /api/v1/chats/{peer_id}/messages/{chat_id}` succeeds:

```json
{
  "event": "chat.message.deleted",
  "data": {
    "messageId": "uuid",
    "conversationId": "uuid"
  },
  "timestamp": "2026-12-15T01:32:00.000000+00:00"
}
```

---

### Notification Events

#### 1. `notification.created`
Sent to the target user when a notification is created:

```json
{
  "event": "notification.created",
  "data": {
    "id": "uuid",
    "userId": "uuid",
    "title": "Booking Confirmed",
    "body": "Your booking has been accepted.",
    "description": "Your booking has been accepted.",
    "type": "booking_created",
    "recipientRole": "customer",
    "bookingId": "uuid-or-null",
    "actionUrl": "/bookings/...",
    "data": {},
    "isRead": false,
    "createdAt": "2026-12-15T01:30:00+00:00"
  },
  "timestamp": "2026-12-15T01:30:00.000000+00:00"
}
```

#### 2. `notification.read`
Sent when `POST /api/v1/notifications/read` marks one or more notifications as read:

- Specific IDs:
  ```json
  {
    "event": "notification.read",
    "data": {
      "ids": ["uuid-1", "uuid-2"],
      "count": 2
    },
    "timestamp": "2026-12-15T01:33:00.000000+00:00"
  }
  ```
- Mark all read:
  ```json
  {
    "event": "notification.read",
    "data": {
      "all": true,
      "count": 5
    },
    "timestamp": "2026-12-15T01:33:00.000000+00:00"
  }
  ```

#### 3. `notification.deleted`
Sent when `DELETE /api/v1/notifications/{notification_id}` or `DELETE /api/v1/notifications` deletes notifications (`ids` is `null` when cleared all):

```json
{
  "event": "notification.deleted",
  "data": {
    "ids": ["uuid-1"],
    "count": 1
  },
  "timestamp": "2026-12-15T01:34:00.000000+00:00"
}
```

---

## 5. Frontend Integration Checklist

1. **One socket per session:** Open `WS /api/v1/ws?token=...` on login (both chat and notifications share it) and close it on logout.
2. **Idempotent optimistic UI:** Send a client-generated `chatID` in `POST /api/v1/chats/send` (or `POST /api/v1/chats/{peer_id}/messages`), and deduplicate incoming `chat.message.created` events by `id` or `clientMessageId`.
3. **Resync after reconnect:** On reconnect after a network drop, fetch `GET /api/v1/chats/inbox`, `GET /api/v1/chats/unread/count`, and `GET /api/v1/notifications/unread/count` to catch events missed while offline.
4. **Canonical user IDs:** WebSocket event payloads use canonical `users.id` for `senderId`, `receiverId`, `readerId`, and `peerId`. REST chat paths (`/{peer_id}/...`) and `chat.typing` accept either `users.id` or profile IDs (`customerId`, `providerId`, `handymanId`).
