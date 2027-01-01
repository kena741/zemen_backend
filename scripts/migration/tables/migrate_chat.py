"""Migrate Supabase `chat` + `chat_inbox` -> normalized `chat_conversations`, `chat_participants`, `chat_messages`."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    get_existing_ids,
    get_table_columns,
    load_user_remap,
    logger,
    make_base_parser,
    open_connections,
    parse_uuid,
    print_summary,
    upsert_batch,
)

VALID_MESSAGE_TYPES = {"text", "image", "video", "audio", "file"}


async def _build_actor_map(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    remap: UserRemap,
    *,
    dry_run: bool,
) -> dict[str, UUID]:
    actor_map: dict[str, UUID] = {}
    valid_users = (
        await get_existing_ids(dst_conn, "users", "id")
        if dst_conn is not None and not dry_run
        else None
    )

    def _register(actor_id: Any, user_id: UUID | None) -> None:
        if actor_id is None or user_id is None:
            return
        if valid_users is not None and user_id not in valid_users:
            return
        key = str(actor_id).strip()
        if key and key not in actor_map:
            actor_map[key] = user_id

    for r in await src_conn.fetch("SELECT id FROM auth.users"):
        _register(r["id"], remap.resolve_any(r["id"]))

    for r in await src_conn.fetch('SELECT id, user_id FROM "public"."customer" WHERE user_id IS NOT NULL'):
        _register(r["id"], remap.resolve_customer(r["user_id"]))

    for r in await src_conn.fetch('SELECT id, user_id FROM "public"."provider" WHERE user_id IS NOT NULL'):
        _register(r["id"], remap.resolve_provider(r["user_id"]))

    for r in await src_conn.fetch('SELECT id, user_id FROM "public"."handyman" WHERE user_id IS NOT NULL'):
        _register(r["id"], remap.resolve_handyman(r["user_id"]))

    if dst_conn is not None:
        for r in await dst_conn.fetch('SELECT id FROM "public"."users"'):
            _register(r["id"], r["id"])
        for r in await dst_conn.fetch('SELECT id, user_id FROM "public"."customer" WHERE user_id IS NOT NULL'):
            _register(r["id"], r["user_id"])
        for r in await dst_conn.fetch('SELECT id, user_id FROM "public"."provider" WHERE user_id IS NOT NULL'):
            _register(r["id"], r["user_id"])

    return actor_map


async def migrate(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    *,
    dry_run: bool,
    on_conflict: str,
    batch_size: int,
    remap: UserRemap | None = None,
) -> list[MigrationResult]:
    t0 = time.monotonic()
    user_remap = remap or load_user_remap()
    actor_map = await _build_actor_map(src_conn, dst_conn, user_remap, dry_run=dry_run)

    raw_chats = await src_conn.fetch('SELECT * FROM "public"."chat"')
    raw_inboxes = await src_conn.fetch('SELECT * FROM "public"."chat_inbox"')

    before_conv = 0
    before_part = 0
    before_msg = 0
    if dst_conn is not None:
        before_conv = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."chat_conversations"'))
        before_part = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."chat_participants"'))
        before_msg = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."chat_messages"'))

    resolved_msgs: list[dict[str, Any]] = []
    conv_bounds: dict[tuple[UUID, UUID], tuple[datetime, datetime]] = {}
    skipped_msgs = 0
    now = datetime.now(timezone.utc)

    for rec in raw_chats:
        r = dict(rec)
        s_key = str(r.get("senderId") or "").strip()
        r_key = str(r.get("receiverId") or "").strip()
        sender_uid = actor_map.get(s_key)
        receiver_uid = actor_map.get(r_key)
        if sender_uid is None or receiver_uid is None or sender_uid == receiver_uid:
            skipped_msgs += 1
            continue

        p1, p2 = (sender_uid, receiver_uid) if sender_uid < receiver_uid else (receiver_uid, sender_uid)
        raw_type = str(r.get("type") or "text").strip().lower()
        msg_type = raw_type if raw_type in VALID_MESSAGE_TYPES else "text"

        created_at = r.get("timestamp") or r.get("created_at") or now
        updated_at = r.get("updated_at") or created_at
        seen = bool(r.get("seen"))
        chat_id_raw = str(r.get("chatID") or "").strip()
        msg_id = parse_uuid(chat_id_raw) or uuid4()

        resolved_msgs.append(
            {
                "id": msg_id,
                "pair": (p1, p2),
                "sender_id": sender_uid,
                "client_message_id": chat_id_raw or None,
                "message_type": msg_type,
                "body": r.get("message"),
                "media_url": r.get("mediaUrl"),
                "read_at": updated_at if seen else None,
                "created_at": created_at,
                "updated_at": updated_at,
            }
        )

        if (p1, p2) not in conv_bounds:
            conv_bounds[(p1, p2)] = (created_at, updated_at)
        else:
            prev_min, prev_max = conv_bounds[(p1, p2)]
            conv_bounds[(p1, p2)] = (min(prev_min, created_at), max(prev_max, updated_at))

    # Resolve archive flags from chat_inbox
    inbox_archived: dict[tuple[UUID, UUID], bool] = {}
    for rec in raw_inboxes:
        r = dict(rec)
        s_uid = actor_map.get(str(r.get("senderId") or "").strip())
        r_uid = actor_map.get(str(r.get("receiverId") or "").strip())
        if s_uid is None or r_uid is None or s_uid == r_uid:
            continue
        pair = (s_uid, r_uid) if s_uid < r_uid else (r_uid, s_uid)
        inbox_archived[pair] = inbox_archived.get(pair, False) or bool(r.get("archive"))

    if skipped_msgs:
        logger.warning("[chat] Skipped %d chat rows with unresolvable or self sender/receiver.", skipped_msgs)

    elapsed_prep = time.monotonic() - t0
    if dry_run or dst_conn is None:
        return [
            MigrationResult(
                table="chat_conversations (from chat)",
                source_count=len(conv_bounds),
                prepared_count=len(conv_bounds),
                skipped_count=0,
                before_count=before_conv,
                after_count=before_conv,
                elapsed_s=elapsed_prep,
            ),
            MigrationResult(
                table="chat_messages (from chat)",
                source_count=len(raw_chats),
                prepared_count=len(resolved_msgs),
                skipped_count=skipped_msgs,
                before_count=before_msg,
                after_count=before_msg,
                elapsed_s=0.0,
            ),
            MigrationResult(
                table="chat_participants (from chat_inbox)",
                source_count=len(raw_inboxes),
                prepared_count=len(conv_bounds) * 2,
                skipped_count=0,
                before_count=before_part,
                after_count=before_part,
                elapsed_s=0.0,
            ),
        ]

    conv_cols = await get_table_columns(dst_conn, "chat_conversations")
    msg_cols = await get_table_columns(dst_conn, "chat_messages")
    part_cols = await get_table_columns(dst_conn, "chat_participants")

    async with dst_conn.transaction():
        # 1. Upsert conversations by unique pair
        conv_rows = [
            {
                "participant_one_id": p1,
                "participant_two_id": p2,
                "created_at": bounds[0],
                "updated_at": bounds[1],
            }
            for (p1, p2), bounds in conv_bounds.items()
        ]
        if conv_rows:
            await upsert_batch(
                dst_conn,
                "chat_conversations",
                ["participant_one_id", "participant_two_id", "created_at", "updated_at"],
                ["participant_one_id", "participant_two_id"],
                conv_cols,
                conv_rows,
                on_conflict="nothing",
                batch_size=batch_size,
            )

        # Fetch canonical conversation IDs
        pair_to_conv_id: dict[tuple[UUID, UUID], UUID] = {}
        for cr in await dst_conn.fetch(
            'SELECT id, participant_one_id, participant_two_id FROM "public"."chat_conversations"'
        ):
            pair_to_conv_id[(cr["participant_one_id"], cr["participant_two_id"])] = cr["id"]

        # 2. Upsert messages (ON CONFLICT DO NOTHING guards id and uq_chat_messages_client_id)
        msg_rows = [
            {
                "id": m["id"],
                "conversation_id": pair_to_conv_id[m["pair"]],
                "sender_id": m["sender_id"],
                "client_message_id": m["client_message_id"],
                "message_type": m["message_type"],
                "body": m["body"],
                "media_url": m["media_url"],
                "read_at": m["read_at"],
                "created_at": m["created_at"],
                "updated_at": m["updated_at"],
            }
            for m in resolved_msgs
            if m["pair"] in pair_to_conv_id
        ]
        if msg_rows:
            await upsert_batch(
                dst_conn,
                "chat_messages",
                [
                    "id",
                    "conversation_id",
                    "sender_id",
                    "client_message_id",
                    "message_type",
                    "body",
                    "media_url",
                    "read_at",
                    "created_at",
                    "updated_at",
                ],
                ["id"],
                msg_cols,
                msg_rows,
                on_conflict="nothing",
                batch_size=batch_size,
                any_unique_conflict=True,
            )

        # 3. Refresh conversation preview only for migrated pairs where preview is empty or older
        migrated_conv_ids = list({pair_to_conv_id[p] for p in conv_bounds if p in pair_to_conv_id})
        if migrated_conv_ids:
            await dst_conn.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (conversation_id)
                        conversation_id,
                        id,
                        sender_id,
                        message_type,
                        media_url,
                        COALESCE(NULLIF(body, ''), CASE WHEN media_url IS NOT NULL THEN '[Media]' ELSE NULL END) AS preview,
                        created_at
                    FROM "public"."chat_messages"
                    WHERE deleted_at IS NULL AND conversation_id = ANY($1::uuid[])
                    ORDER BY conversation_id, created_at DESC
                )
                UPDATE "public"."chat_conversations" cc
                SET
                    last_message_id = latest.id,
                    last_sender_id = latest.sender_id,
                    last_message_type = latest.message_type,
                    last_media_url = latest.media_url,
                    last_message_preview = latest.preview,
                    last_message_at = latest.created_at,
                    updated_at = GREATEST(cc.updated_at, latest.created_at)
                FROM latest
                WHERE cc.id = latest.conversation_id
                  AND (cc.last_message_at IS NULL OR cc.last_message_at < latest.created_at)
                """,
                migrated_conv_ids,
            )

        # 4. Seed chat_participants non-destructively (ON CONFLICT DO NOTHING)
        part_rows: list[dict[str, Any]] = []
        for (p1, p2) in conv_bounds:
            conv_id = pair_to_conv_id.get((p1, p2))
            if conv_id is None:
                continue
            archived = inbox_archived.get((p1, p2), False)
            for uid in (p1, p2):
                unread = sum(
                    1
                    for m in resolved_msgs
                    if m["pair"] == (p1, p2)
                    and m["sender_id"] != uid
                    and m["read_at"] is None
                )
                last_read_candidates = [
                    m["read_at"]
                    for m in resolved_msgs
                    if m["pair"] == (p1, p2)
                    and m["sender_id"] != uid
                    and m["read_at"] is not None
                ]
                part_rows.append(
                    {
                        "conversation_id": conv_id,
                        "user_id": uid,
                        "unread_count": unread,
                        "is_archived": archived,
                        "last_read_at": max(last_read_candidates) if last_read_candidates else None,
                    }
                )
        if part_rows:
            await upsert_batch(
                dst_conn,
                "chat_participants",
                ["conversation_id", "user_id", "unread_count", "is_archived", "last_read_at"],
                ["conversation_id", "user_id"],
                part_cols,
                part_rows,
                on_conflict="nothing",
                batch_size=batch_size,
            )

    after_conv = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."chat_conversations"'))
    after_part = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."chat_participants"'))
    after_msg = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."chat_messages"'))
    total_el = time.monotonic() - t0
    return [
        MigrationResult(
            table="chat_conversations (from chat)",
            source_count=len(conv_bounds),
            prepared_count=len(conv_bounds),
            skipped_count=0,
            before_count=before_conv,
            after_count=after_conv,
            elapsed_s=total_el,
        ),
        MigrationResult(
            table="chat_messages (from chat)",
            source_count=len(raw_chats),
            prepared_count=len(resolved_msgs),
            skipped_count=skipped_msgs,
            before_count=before_msg,
            after_count=after_msg,
            elapsed_s=0.0,
        ),
        MigrationResult(
            table="chat_participants (from chat_inbox)",
            source_count=len(raw_inboxes),
            prepared_count=len(conv_bounds) * 2,
            skipped_count=0,
            before_count=before_part,
            after_count=after_part,
            elapsed_s=0.0,
        ),
    ]


async def run(args) -> int:
    async with open_connections(args) as (src_conn, dst_conn, _env):
        results = await migrate(
            src_conn,
            dst_conn,
            dry_run=args.dry_run,
            on_conflict=args.on_conflict,
            batch_size=args.batch_size,
        )
    print_summary(results, args.dry_run)
    return 0


def main() -> int:
    args = make_base_parser("Migrate chat & chat_inbox -> normalized chat tables.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
