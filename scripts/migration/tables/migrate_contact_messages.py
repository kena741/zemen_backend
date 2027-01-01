"""Migrate `contact_messages` (splits `name` -> `first_name`, `last_name`)."""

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

IGNORED_COLS = {"name"}


def _transform(row: dict[str, Any]) -> dict[str, Any]:
    full_name = (row.get("name") or "").strip()
    if full_name:
        parts = full_name.split(None, 1)
        row["first_name"] = parts[0]
        row["last_name"] = parts[1] if len(parts) > 1 else ""
    else:
        row["first_name"] = ""
        row["last_name"] = ""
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
        "contact_messages",
        dry_run=dry_run,
        on_conflict=on_conflict,
        batch_size=batch_size,
        ignored_cols=IGNORED_COLS,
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
    args = make_base_parser("Migrate contact_messages from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
