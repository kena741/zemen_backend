# Chat Data Migration Guide (`chat` & `chat_inbox` → Normalized Tables)

This document describes how to migrate historical chat data from the legacy Supabase `chat` and `chat_inbox` tables into the normalized backend tables introduced in migration `0021_normalize_chat_notif`:

- `chat_conversations`
- `chat_participants`
- `chat_messages`

> **Note:** Migration `0021_normalize_chat_notif` intentionally skips migrating historical rows from `chat` and `chat_inbox` because the source of truth for legacy chat data remains in Supabase. Use this guide when performing the backfill from Supabase into the backend database.

---

## 1. Schema Mapping

| Legacy Table / Column | Target Table / Column | Transformation Rule |
|---|---|---|
| `chat."chatID"` | `chat_messages.id` & `client_message_id` | If `"chatID"` is a valid UUID, reuse as `id`; otherwise `gen_random_uuid()`, and always preserve `"chatID"` in `client_message_id` for idempotency. |
| `chat."senderId"` | `chat_messages.sender_id` | Resolve `Text` ID (`users.id`, `customer.id`, `provider.id`, or `handyman.id`) to canonical `users.id` (`UUID`). |
| `chat."receiverId"` | Conversation peer (`users.id`) | Resolve `Text` ID to canonical `users.id` (`UUID`). |
| `chat.type` | `chat_messages.message_type` | Lowercase and clamp to `('text', 'image', 'video', 'audio', 'file')` (default `'text'`). |
| `chat.message` | `chat_messages.body` | Direct copy. |
| `chat."mediaUrl"` | `chat_messages.media_url` | Direct copy. |
| `chat.seen` | `chat_messages.read_at` / `chat_participants.unread_count` | If `seen = true`, set `read_at = COALESCE(updated_at, timestamp, created_at)`. Unread count per participant = count of inbound messages with `COALESCE(seen, false) = false`. |
| `chat.timestamp` / `created_at` | `chat_messages.created_at` | `COALESCE(timestamp, created_at, now())`. |
| `chat_inbox.archive` | `chat_participants.is_archived` | Propagate `COALESCE(archive, false)` to both participant rows for the pair. |

---

## 2. Pre-Migration Checks

Before running the backfill:

1. **Snapshot / Backup** the target backend database and verify `users`, `customer`, `provider`, and `handyman` tables are already synced with Supabase `user_id` values.
2. **Stage legacy tables** (e.g., via `pg_dump --table=chat --table=chat_inbox` from Supabase into a temporary schema such as `legacy_import.chat` and `legacy_import.chat_inbox` so production tables aren't locked or polluted).
3. **Audit unresolvable identities** (messages whose `senderId` or `receiverId` is non-UUID or has no matching `users` / `customer` / `provider` / `handyman` record):

```sql
WITH identity_map AS (
    SELECT id::text AS actor_id, id AS user_id FROM users
    UNION ALL
    SELECT id::text AS actor_id, user_id FROM customer WHERE user_id IS NOT NULL
    UNION ALL
    SELECT id::text AS actor_id, user_id FROM provider WHERE user_id IS NOT NULL
    UNION ALL
    SELECT id::text AS actor_id, user_id FROM handyman WHERE user_id IS NOT NULL
)
SELECT
    COUNT(*) AS total_rows,
    COUNT(*) FILTER (WHERE s.user_id IS NULL OR r.user_id IS NULL) AS unresolved_rows,
    COUNT(*) FILTER (WHERE s.user_id = r.user_id) AS self_messages
FROM legacy_import.chat c
LEFT JOIN identity_map s ON s.actor_id = btrim(c."senderId")
LEFT JOIN identity_map r ON r.actor_id = btrim(c."receiverId");
```

---

## 3. Idempotent SQL Backfill Script

Run inside a transaction against the target database after staging `legacy_import.chat` and `legacy_import.chat_inbox`:

```sql
BEGIN;

-- 1. Build unified actor -> canonical users.id map
CREATE TEMP TABLE _actor_user_map ON COMMIT DROP AS
SELECT DISTINCT ON (actor_id) actor_id, user_id
FROM (
    SELECT id::text AS actor_id, id AS user_id, 1 AS prio FROM users
    UNION ALL
    SELECT id::text AS actor_id, user_id, 2 AS prio FROM customer WHERE user_id IS NOT NULL
    UNION ALL
    SELECT id::text AS actor_id, user_id, 3 AS prio FROM provider WHERE user_id IS NOT NULL
    UNION ALL
    SELECT id::text AS actor_id, user_id, 4 AS prio FROM handyman WHERE user_id IS NOT NULL
) t
ORDER BY actor_id, prio;

CREATE INDEX ON _actor_user_map (actor_id);

-- 2. Resolve valid 1-to-1 messages
CREATE TEMP TABLE _resolved_messages ON COMMIT DROP AS
SELECT
    CASE
        WHEN c."chatID" ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        THEN c."chatID"::uuid
        ELSE gen_random_uuid()
    END AS msg_id,
    c."chatID" AS client_message_id,
    s.user_id AS sender_user_id,
    r.user_id AS receiver_user_id,
    LEAST(s.user_id, r.user_id) AS participant_one_id,
    GREATEST(s.user_id, r.user_id) AS participant_two_id,
    CASE
        WHEN lower(btrim(COALESCE(c.type, 'text'))) IN ('text', 'image', 'video', 'audio', 'file')
        THEN lower(btrim(COALESCE(c.type, 'text')))
        ELSE 'text'
    END AS message_type,
    c.message AS body,
    c."mediaUrl" AS media_url,
    COALESCE(c.seen, false) AS seen,
    COALESCE(c.timestamp, c.created_at, now()) AS created_at,
    COALESCE(c.updated_at, c.timestamp, c.created_at, now()) AS updated_at
FROM legacy_import.chat c
JOIN _actor_user_map s ON s.actor_id = btrim(c."senderId")
JOIN _actor_user_map r ON r.actor_id = btrim(c."receiverId")
WHERE s.user_id <> r.user_id;

-- 3. Upsert conversations from resolved messages
INSERT INTO chat_conversations (
    participant_one_id,
    participant_two_id,
    created_at,
    updated_at
)
SELECT DISTINCT
    participant_one_id,
    participant_two_id,
    MIN(created_at) OVER (PARTITION BY participant_one_id, participant_two_id),
    MAX(updated_at) OVER (PARTITION BY participant_one_id, participant_two_id)
FROM _resolved_messages
ON CONFLICT (participant_one_id, participant_two_id) DO NOTHING;

-- 4. Insert messages idempotently
INSERT INTO chat_messages (
    id,
    conversation_id,
    sender_id,
    client_message_id,
    message_type,
    body,
    media_url,
    read_at,
    created_at,
    updated_at
)
SELECT
    rm.msg_id,
    cc.id,
    rm.sender_user_id,
    rm.client_message_id,
    rm.message_type,
    rm.body,
    rm.media_url,
    CASE WHEN rm.seen THEN rm.updated_at ELSE NULL END,
    rm.created_at,
    rm.updated_at
FROM _resolved_messages rm
JOIN chat_conversations cc
  ON cc.participant_one_id = rm.participant_one_id
 AND cc.participant_two_id = rm.participant_two_id
ON CONFLICT DO NOTHING;

-- 5. Refresh conversation preview metadata from latest message
WITH latest AS (
    SELECT DISTINCT ON (conversation_id)
        conversation_id,
        id,
        sender_id,
        message_type,
        media_url,
        COALESCE(NULLIF(body, ''), CASE WHEN media_url IS NOT NULL THEN '[Media]' ELSE NULL END) AS preview,
        created_at
    FROM chat_messages
    WHERE deleted_at IS NULL
    ORDER BY conversation_id, created_at DESC
)
UPDATE chat_conversations cc
SET
    last_message_id = latest.id,
    last_sender_id = latest.sender_id,
    last_message_type = latest.message_type,
    last_media_url = latest.media_url,
    last_message_preview = latest.preview,
    last_message_at = latest.created_at,
    updated_at = GREATEST(cc.updated_at, latest.created_at)
FROM latest
WHERE cc.id = latest.conversation_id;

-- 6. Seed chat_participants with unread counts and archived flags
WITH inbox_archive AS (
    SELECT
        LEAST(s.user_id, r.user_id) AS participant_one_id,
        GREATEST(s.user_id, r.user_id) AS participant_two_id,
        BOOL_OR(COALESCE(ci.archive, false)) AS is_archived
    FROM legacy_import.chat_inbox ci
    JOIN _actor_user_map s ON s.actor_id = btrim(ci."senderId")
    JOIN _actor_user_map r ON r.actor_id = btrim(ci."receiverId")
    WHERE s.user_id <> r.user_id
    GROUP BY 1, 2
),
participant_pairs AS (
    SELECT cc.id AS conversation_id, cc.participant_one_id AS user_id, cc.participant_one_id, cc.participant_two_id
    FROM chat_conversations cc
    UNION ALL
    SELECT cc.id AS conversation_id, cc.participant_two_id AS user_id, cc.participant_one_id, cc.participant_two_id
    FROM chat_conversations cc
)
INSERT INTO chat_participants (
    conversation_id,
    user_id,
    unread_count,
    is_archived,
    last_read_at
)
SELECT
    pp.conversation_id,
    pp.user_id,
    COALESCE((
        SELECT COUNT(*)
        FROM chat_messages cm
        WHERE cm.conversation_id = pp.conversation_id
          AND cm.sender_id <> pp.user_id
          AND cm.read_at IS NULL
          AND cm.deleted_at IS NULL
    ), 0),
    COALESCE(ia.is_archived, false),
    (
        SELECT MAX(cm.read_at)
        FROM chat_messages cm
        WHERE cm.conversation_id = pp.conversation_id
          AND cm.sender_id <> pp.user_id
          AND cm.read_at IS NOT NULL
    )
FROM participant_pairs pp
LEFT JOIN inbox_archive ia
  ON ia.participant_one_id = pp.participant_one_id
 AND ia.participant_two_id = pp.participant_two_id
ON CONFLICT (conversation_id, user_id) DO UPDATE
SET
    unread_count = EXCLUDED.unread_count,
    is_archived = EXCLUDED.is_archived,
    last_read_at = COALESCE(chat_participants.last_read_at, EXCLUDED.last_read_at);

COMMIT;
```

---

## 4. Post-Migration Verification

1. Compare counts:
   - Total resolved legacy messages vs. `SELECT COUNT(*) FROM chat_messages`.
   - Distinct conversation pairs vs. `SELECT COUNT(*) FROM chat_conversations`.
   - Confirm `SELECT COUNT(*) FROM chat_participants` equals `2 * COUNT(chat_conversations)`.
2. Spot-check `GET /api/v1/chats/inbox`, `GET /api/v1/chats/unread/count`, and `GET /api/v1/chats/{peer_id}/messages` for dual-role and single-role users.
3. Drop the temporary `legacy_import` schema once verified.
