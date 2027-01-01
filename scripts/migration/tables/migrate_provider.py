"""Migrate `provider` (drops deleted/password cols, casts walletAmount -> numeric, remaps user_id)."""

from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from typing import Any

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    clean_email,
    clean_phone,
    fetch_all_paginated,
    get_primary_key_columns,
    get_table_columns,
    load_user_remap,
    make_base_parser,
    open_connections,
    parse_numeric,
    print_summary,
    upsert_batch,
)

IGNORED_COLS = {
    "password",
    "deleted_at",
    "deleted_email",
    "deleted_phone",
    "referred_by",
}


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
    src_rows = await fetch_all_paginated(src_conn, "provider", page_size=batch_size)

    before_count = (
        int(await dst_conn.fetchval('SELECT count(*) FROM "public"."provider"'))
        if dst_conn is not None
        else 0
    )

    rows: list[dict[str, Any]] = []
    for rec in src_rows:
        row = dict(rec)
        row["email"] = clean_email(row.get("email"))
        if row.get("phoneNumber"):
            row["phoneNumber"] = clean_phone(row["phoneNumber"]) or row["phoneNumber"]
        row["user_id"] = user_remap.resolve_provider(row.get("user_id"))

        if row.get("verified_subcategory_ids") is None:
            row["verified_subcategory_ids"] = []
        if row.get("socialLinks") is None:
            row["socialLinks"] = {}

        wallet_dec = parse_numeric(row.get("walletAmount"), Decimal("0.00"))
        row["walletAmount"] = wallet_dec

        # Populate Staging snake_case mirror columns
        row["first_name"] = row.get("firstName")
        row["last_name"] = row.get("lastName")
        row["user_name"] = row.get("userName")
        row["phone_number"] = row.get("phoneNumber")
        row["profile_image"] = row.get("profileImage")
        row["country_code"] = row.get("countryCode")
        row["user_type"] = row.get("userType")
        row["fcm_token"] = row.get("fcmToken")
        row["signup_source"] = row.get("signupSource")
        row["profession_id"] = row.get("professionId")
        row["category_id"] = row.get("categoryId")
        row["social_links"] = row.get("socialLinks")
        row["is_active"] = row.get("active")
        row["created_at"] = row.get("createdAt")
        row["updated_at"] = row.get("updateAt")
        row["wallet_amount"] = str(wallet_dec) if wallet_dec is not None else "0"
        rows.append(row)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="provider",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=0,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "provider")
    pk_cols = await get_primary_key_columns(dst_conn, "provider")
    cols = [c for c in rows[0].keys() if c not in IGNORED_COLS and c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "provider",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."provider"'))
    return MigrationResult(
        table="provider",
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
    args = make_base_parser("Migrate provider from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
