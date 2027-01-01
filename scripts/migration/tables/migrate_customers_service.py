"""Migrate `customers_service` (validates customer_id FK)."""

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
    src_rows = await src_conn.fetch('SELECT * FROM "public"."customers_service"')
    valid_customers: set[UUID] | None = None
    before_count = 0
    if dst_conn is not None:
        before_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."customers_service"'))
        valid_customers = await get_existing_ids(dst_conn, "customer", "id")

    rows: list[dict[str, Any]] = []
    skipped = 0
    for rec in src_rows:
        row = dict(rec)
        cid = row.get("customer_id")
        if not dry_run and valid_customers is not None and cid is not None and cid not in valid_customers:
            skipped += 1
            continue
        rows.append(row)

    if skipped:
        logger.warning("[customers_service] Skipped %d orphan rows (missing customer).", skipped)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="customers_service",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "customers_service")
    pk_cols = await get_primary_key_columns(dst_conn, "customers_service")
    cols = [c for c in rows[0].keys() if c in dst_cols] if rows else []
    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "customers_service",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )
    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."customers_service"'))
    return MigrationResult(
        table="customers_service",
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
    args = make_base_parser("Migrate customers_service from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
