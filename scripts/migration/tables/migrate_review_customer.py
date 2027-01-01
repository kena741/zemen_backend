"""Migrate `review_customer` (guards FKs on serviceId/customerId/bookingId, mirrors review)."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from uuid import UUID

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    get_existing_ids,
    get_primary_key_columns,
    get_table_columns,
    logger,
    make_base_parser,
    open_connections,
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
) -> MigrationResult:
    t0 = time.monotonic()
    src_rows = await src_conn.fetch('SELECT * FROM "public"."review_customer"')

    valid_services: set[UUID] | None = None
    valid_customers: set[UUID] | None = None
    valid_bookings: set[UUID] | None = None
    before_count = 0

    if dst_conn is not None:
        before_count = int(
            await dst_conn.fetchval('SELECT count(*) FROM "public"."review_customer"')
        )
        valid_services = await get_existing_ids(dst_conn, "service", "id")
        valid_customers = await get_existing_ids(dst_conn, "customer", "id")
        valid_bookings = await get_existing_ids(dst_conn, "booked_service", "id")

    rows: list[dict[str, Any]] = []
    skipped = 0
    for rec in src_rows:
        row = dict(rec)
        sid = row.get("serviceId")
        if sid is None or (not dry_run and valid_services is not None and sid not in valid_services):
            skipped += 1
            continue

        if not dry_run and dst_conn is not None:
            if row.get("customerId") not in (valid_customers or set()):
                row["customerId"] = None
            if row.get("bookingId") not in (valid_bookings or set()):
                row["bookingId"] = None

        row["review"] = row.get("comment")
        row["createdAt"] = row.get("created_at")
        rows.append(row)

    if skipped:
        logger.warning("[review_customer] Skipped %d rows missing serviceId FK.", skipped)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="review_customer",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "review_customer")
    pk_cols = await get_primary_key_columns(dst_conn, "review_customer")
    cols = [c for c in rows[0].keys() if c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "review_customer",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."review_customer"'))
    return MigrationResult(
        table="review_customer",
        source_count=len(src_rows),
        prepared_count=len(rows),
        skipped_count=skipped,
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
    args = make_base_parser("Migrate review_customer from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
