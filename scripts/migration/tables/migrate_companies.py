"""Migrate `companies` (ensures non-null created_at/updated_at and mirrors trade_name/legal_name)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    make_base_parser,
    migrate_simple_table,
    open_connections,
    print_summary,
)


def _transform(row: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    if row.get("created_at") is None:
        row["created_at"] = now
    if row.get("updated_at") is None:
        row["updated_at"] = row["created_at"]
    row["legal_name"] = row.get("name")
    row["trade_name"] = row.get("company_name") or row.get("name")
    return row


async def migrate(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    *,
    dry_run: bool,
    on_conflict: str,
    batch_size: int,
) -> MigrationResult:
    return await migrate_simple_table(
        src_conn,
        dst_conn,
        "companies",
        dry_run=dry_run,
        on_conflict=on_conflict,
        batch_size=batch_size,
        row_transform=_transform,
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
    args = make_base_parser("Migrate companies from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
