"""Migrate `service_tier_payment` (casts provider_id -> uuid, populates tier_id/tier_name/payment_status)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    get_primary_key_columns,
    get_table_columns,
    load_user_remap,
    make_base_parser,
    open_connections,
    parse_uuid,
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
    src_rows = await src_conn.fetch('SELECT * FROM "public"."service_tier_payment"')

    before_count = (
        int(await dst_conn.fetchval('SELECT count(*) FROM "public"."service_tier_payment"'))
        if dst_conn is not None
        else 0
    )

    rows: list[dict[str, Any]] = []
    skipped = 0
    for rec in src_rows:
        r = dict(rec)
        pid = parse_uuid(r.get("provider_id"))
        if pid is None:
            skipped += 1
            continue

        to_tier = r.get("to_tier_max")
        chapa_status = r.get("chapa_status")
        created_at = r.get("created_at") or datetime.now(timezone.utc)
        uid = user_remap.resolve_provider(r.get("user_id"))

        rows.append(
            {
                "id": r["id"],
                "provider_id": pid,
                "user_id": str(uid) if uid is not None else None,
                "from_tier_max": r.get("from_tier_max"),
                "to_tier_max": to_tier,
                "tier_id": int(to_tier) if to_tier is not None else None,
                "tier_name": f"Tier {to_tier}" if to_tier is not None else "Tier",
                "amount": r["amount"],
                "tx_ref": r.get("tx_ref"),
                "chapa_status": chapa_status,
                "payment_status": chapa_status or "success",
                "created_at": created_at,
                "updated_at": created_at,
            }
        )

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="service_tier_payment",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "service_tier_payment")
    pk_cols = await get_primary_key_columns(dst_conn, "service_tier_payment")
    cols = [c for c in rows[0].keys() if c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "service_tier_payment",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(
        await dst_conn.fetchval('SELECT count(*) FROM "public"."service_tier_payment"')
    )
    return MigrationResult(
        table="service_tier_payment",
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
    args = make_base_parser("Migrate service_tier_payment from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
