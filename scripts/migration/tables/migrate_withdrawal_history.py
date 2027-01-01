"""Migrate `withdrawal_history` (casts amount text -> numeric, mirrors snake_case cols)."""

from __future__ import annotations

import asyncio
from typing import Any

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    make_base_parser,
    migrate_simple_table,
    open_connections,
    parse_numeric,
    print_summary,
)


def _transform(row: dict[str, Any]) -> dict[str, Any]:
    row["amount"] = parse_numeric(row.get("amount"))
    row["account_holder_name"] = row.get("holderName")
    row["account_number"] = row.get("accountNumber")
    row["bank_name"] = row.get("bankName")
    row["createdAt"] = row.get("createdDate")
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
        "withdrawal_history",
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
    args = make_base_parser("Migrate withdrawal_history from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
