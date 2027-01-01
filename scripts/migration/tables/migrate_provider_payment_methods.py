"""Migrate `provider_payment_methods` (guards NOT NULL accountNumber, mirrors legacy alias cols)."""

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
    if row.get("accountNumber") is None:
        row["accountNumber"] = ""
    row["accountHolderName"] = row.get("holderName")
    row["bankCode"] = row.get("method_code")
    row["createdAt"] = row.get("created_at")
    row["updatedAt"] = row.get("updated_at")
    row["isDefault"] = row.get("is_default")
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
        "provider_payment_methods",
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
    args = make_base_parser("Migrate provider_payment_methods from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
