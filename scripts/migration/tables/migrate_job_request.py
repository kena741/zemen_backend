"""Migrate `job_request` (drops needs_discussion, casts status enum -> text, guards FKs)."""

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

IGNORED_COLS = {"needs_discussion"}


async def migrate(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    *,
    dry_run: bool,
    on_conflict: str,
    batch_size: int,
) -> MigrationResult:
    t0 = time.monotonic()
    src_rows = await src_conn.fetch('SELECT * FROM "public"."job_request"')

    valid_customers: set[UUID] | None = None
    valid_providers: set[UUID] | None = None
    valid_services: set[UUID] | None = None
    before_count = 0

    if dst_conn is not None:
        before_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."job_request"'))
        valid_customers = await get_existing_ids(dst_conn, "customer", "id")
        valid_providers = await get_existing_ids(dst_conn, "provider", "id")
        valid_services = await get_existing_ids(dst_conn, "service", "id")

    rows: list[dict[str, Any]] = []
    for rec in src_rows:
        row = dict(rec)
        if row.get("status") is not None:
            row["status"] = str(row["status"])
        if not dry_run and dst_conn is not None:
            if row.get("customerId") not in (valid_customers or set()):
                row["customerId"] = None
            if row.get("providerId") not in (valid_providers or set()):
                row["providerId"] = None
            if row.get("serviceId") not in (valid_services or set()):
                row["serviceId"] = None

        row["customer_id"] = row.get("customerId")
        row["service_id"] = row.get("serviceId")
        row["created_at"] = row.get("createdAt")
        rows.append(row)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="job_request",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=0,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "job_request")
    pk_cols = await get_primary_key_columns(dst_conn, "job_request")
    cols = [c for c in rows[0].keys() if c not in IGNORED_COLS and c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "job_request",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."job_request"'))
    return MigrationResult(
        table="job_request",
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
    args = make_base_parser("Migrate job_request from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
