"""Migrate `customer_service_details` (casts float8 -> numeric/int4, checks FK)."""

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
) -> MigrationResult:
    t0 = time.monotonic()
    src_rows = await src_conn.fetch('SELECT * FROM "public"."customer_service_details"')
    valid_parents: set[UUID] | None = None
    before_count = 0
    if dst_conn is not None:
        before_count = int(
            await dst_conn.fetchval('SELECT count(*) FROM "public"."customer_service_details"')
        )
        valid_parents = await get_existing_ids(dst_conn, "customers_service", "id")

    rows: list[dict[str, Any]] = []
    skipped = 0
    for rec in src_rows:
        row = dict(rec)
        csid = row.get("customer_service_id")
        if not dry_run and valid_parents is not None and csid is not None and csid not in valid_parents:
            skipped += 1
            continue
        row["price"] = parse_numeric(row.get("price"))
        row["review_sum"] = parse_numeric(row.get("review_sum"))
        if row.get("review_count") is not None:
            row["review_count"] = int(row["review_count"])
        rows.append(row)

    if skipped:
        logger.warning("[customer_service_details] Skipped %d orphan rows.", skipped)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="customer_service_details",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "customer_service_details")
    pk_cols = await get_primary_key_columns(dst_conn, "customer_service_details")
    cols = [c for c in rows[0].keys() if c in dst_cols] if rows else []
    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "customer_service_details",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )
    after_count = int(
        await dst_conn.fetchval('SELECT count(*) FROM "public"."customer_service_details"')
    )
    return MigrationResult(
        table="customer_service_details",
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
    args = make_base_parser("Migrate customer_service_details from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
