"""Migrate `notification` (maps description -> body, backfills/remaps user_id & sender_id, guards FKs)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    get_existing_ids,
    get_primary_key_columns,
    get_table_columns,
    load_user_remap,
    make_base_parser,
    open_connections,
    print_summary,
    upsert_batch,
)

IGNORED_COLS = {"description"}


async def migrate(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    *,
    dry_run: bool,
    on_conflict: str,
    batch_size: int,
    remap: UserRemap | None = None,
) -> MigrationResult:
    t0 = time.monotonic()
    user_remap = remap or load_user_remap()
    src_rows = await src_conn.fetch('SELECT * FROM "public"."notification"')

    cust_uid_map = {
        r["id"]: user_remap.resolve_customer(r["user_id"])
        for r in await src_conn.fetch('SELECT id, user_id FROM "public"."customer" WHERE user_id IS NOT NULL')
    }
    prov_uid_map = {
        r["id"]: user_remap.resolve_provider(r["user_id"])
        for r in await src_conn.fetch('SELECT id, user_id FROM "public"."provider" WHERE user_id IS NOT NULL')
    }
    hnd_uid_map = {
        r["id"]: user_remap.resolve_handyman(r["user_id"])
        for r in await src_conn.fetch('SELECT id, user_id FROM "public"."handyman" WHERE user_id IS NOT NULL')
    }

    valid_users: set[UUID] | None = None
    valid_customers: set[UUID] | None = None
    valid_providers: set[UUID] | None = None
    valid_handymen: set[UUID] | None = None
    valid_bookings: set[UUID] | None = None
    before_count = 0

    if dst_conn is not None:
        before_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."notification"'))
        valid_users = await get_existing_ids(dst_conn, "users", "id")
        valid_customers = await get_existing_ids(dst_conn, "customer", "id")
        valid_providers = await get_existing_ids(dst_conn, "provider", "id")
        valid_handymen = await get_existing_ids(dst_conn, "handyman", "id")
        valid_bookings = await get_existing_ids(dst_conn, "booked_service", "id")

    rows: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)
    for rec in src_rows:
        row = dict(rec)
        cid = row.get("customer_id")
        pid = row.get("provider_id")
        hid = row.get("handyman_id")
        bid = row.get("booking_id")

        if not dry_run and dst_conn is not None:
            if cid is not None and cid not in (valid_customers or set()):
                cid = None
            if pid is not None and pid not in (valid_providers or set()):
                pid = None
            if hid is not None and hid not in (valid_handymen or set()):
                hid = None
            if bid is not None and bid not in (valid_bookings or set()):
                bid = None

        row["customer_id"] = cid
        row["provider_id"] = pid
        row["handyman_id"] = hid
        row["booking_id"] = bid

        # Backfill user_id from profile if missing
        uid: UUID | None = None
        if pid is not None and pid in prov_uid_map:
            uid = prov_uid_map[pid]
        elif cid is not None and cid in cust_uid_map:
            uid = cust_uid_map[cid]
        elif hid is not None and hid in hnd_uid_map:
            uid = hnd_uid_map[hid]

        sender_id = user_remap.resolve_any(row.get("sender_id"))
        if not dry_run and valid_users is not None:
            if uid is not None and uid not in valid_users:
                uid = None
            if sender_id is not None and sender_id not in valid_users:
                sender_id = None

        row["user_id"] = uid
        row["sender_id"] = sender_id
        row["body"] = row.get("description")
        row["recipient_role"] = (row.get("recipient_role") or "").strip() or "customer"
        row["type"] = (row.get("type") or "").strip() or "general"
        row["is_read"] = bool(row.get("is_read")) if row.get("is_read") is not None else False
        row["created_at"] = row.get("created_at") or now
        rows.append(row)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="notification",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=0,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "notification")
    pk_cols = await get_primary_key_columns(dst_conn, "notification")
    cols = [c for c in rows[0].keys() if c not in IGNORED_COLS and c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "notification",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."notification"'))
    return MigrationResult(
        table="notification",
        source_count=len(src_rows),
        prepared_count=len(rows),
        skipped_count=0,
        before_count=before_count,
        after_count=after_count,
        elapsed_s=time.monotonic() - t0,
    )


async def run(args) -> int:
    async with open_connections(args) as (src_conn, dst_conn, _env):
        res = await migrate(
            src_conn,
            dst_conn,
            dry_run=args.dry_run,
            on_conflict=args.on_conflict,
            batch_size=args.batch_size,
        )
    print_summary([res], args.dry_run)
    return 0


def main() -> int:
    args = make_base_parser("Migrate notification from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
