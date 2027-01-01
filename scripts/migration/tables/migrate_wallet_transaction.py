"""Migrate `wallet_transaction` (casts amount text -> numeric, remaps userId, guards FKs)."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from uuid import UUID

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    fetch_all_paginated,
    get_existing_ids,
    get_primary_key_columns,
    get_table_columns,
    load_user_remap,
    make_base_parser,
    open_connections,
    parse_numeric,
    print_summary,
    upsert_batch,
)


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
    src_rows = await fetch_all_paginated(src_conn, "wallet_transaction", page_size=batch_size)

    valid_customers: set[UUID] | None = None
    valid_providers: set[UUID] | None = None
    before_count = 0

    if dst_conn is not None:
        before_count = int(
            await dst_conn.fetchval('SELECT count(*) FROM "public"."wallet_transaction"')
        )
        valid_customers = await get_existing_ids(dst_conn, "customer", "id")
        valid_providers = await get_existing_ids(dst_conn, "provider", "id")

    rows: list[dict[str, Any]] = []
    for rec in src_rows:
        row = dict(rec)
        row["amount"] = parse_numeric(row.get("amount"))

        cid = row.get("customer_id")
        pid = row.get("provider_id")
        if not dry_run and dst_conn is not None:
            if cid is not None and cid not in (valid_customers or set()):
                cid = None
            if pid is not None and pid not in (valid_providers or set()):
                pid = None
        row["customer_id"] = cid
        row["provider_id"] = pid

        if pid is not None and cid is None:
            resolved_uid = user_remap.resolve_provider(row.get("userId"))
        elif cid is not None and pid is None:
            resolved_uid = user_remap.resolve_customer(row.get("userId"))
        else:
            resolved_uid = user_remap.resolve_any(row.get("userId"))

        row["userId"] = resolved_uid
        row["user_id"] = resolved_uid
        row["created_at"] = row.get("createdDate")
        row["payment_method"] = row.get("paymentType")
        rows.append(row)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="wallet_transaction",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=0,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "wallet_transaction")
    pk_cols = await get_primary_key_columns(dst_conn, "wallet_transaction")
    cols = [c for c in rows[0].keys() if c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "wallet_transaction",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(
        await dst_conn.fetchval('SELECT count(*) FROM "public"."wallet_transaction"')
    )
    return MigrationResult(
        table="wallet_transaction",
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
    args = make_base_parser("Migrate wallet_transaction from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
