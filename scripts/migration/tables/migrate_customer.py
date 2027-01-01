"""Migrate `customer` (drops deleted/legacy cols, applies user_id remap, enforces FK)."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from uuid import UUID

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    clean_email,
    clean_phone,
    fetch_all_paginated,
    get_existing_ids,
    get_primary_key_columns,
    get_table_columns,
    load_user_remap,
    logger,
    make_base_parser,
    open_connections,
    print_summary,
    upsert_batch,
)

IGNORED_COLS = {
    "password",
    "deleted_at",
    "deleted_email",
    "deleted_phone",
    "referral_source",
    "referral_source_at",
}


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
    src_rows = await fetch_all_paginated(src_conn, "customer", page_size=batch_size)

    valid_user_ids: set[UUID] | None = None
    before_count = 0
    if dst_conn is not None:
        before_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."customer"'))
        valid_user_ids = await get_existing_ids(dst_conn, "users", "id")

    rows: list[dict[str, Any]] = []
    nulled_user_ids = 0
    for rec in src_rows:
        row = dict(rec)
        row["email"] = clean_email(row.get("email"))
        if row.get("phone"):
            row["phone"] = clean_phone(row["phone"]) or row["phone"]

        uid = user_remap.resolve_customer(row.get("user_id"))
        if uid is not None and valid_user_ids is not None and not dry_run and uid not in valid_user_ids:
            uid = None
            nulled_user_ids += 1
        row["user_id"] = uid

        # Populate Staging mirror columns
        row["phone_number"] = row.get("phone")
        row["profile_image"] = row.get("profile_pic")
        row["is_active"] = row.get("active")
        rows.append(row)

    if nulled_user_ids:
        logger.warning("[customer] Set user_id=NULL for %d rows missing target users row.", nulled_user_ids)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="customer",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=0,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "customer")
    pk_cols = await get_primary_key_columns(dst_conn, "customer")
    cols = [c for c in rows[0].keys() if c not in IGNORED_COLS and c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "customer",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."customer"'))
    return MigrationResult(
        table="customer",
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
    args = make_base_parser("Migrate customer from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
