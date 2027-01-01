"""Migrate `sub_category` (populates Staging `title` and `active` mirror columns)."""

from __future__ import annotations

import asyncio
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
    row["title"] = row.get("subCategoryName")
    row["active"] = True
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
        "sub_category",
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
    args = make_base_parser("Migrate sub_category from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
