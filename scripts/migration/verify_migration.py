"""Read-only post-migration verification for Supabase -> Staging."""

from __future__ import annotations

import argparse
import asyncio

from scripts.migration.common import (
    load_env_defaults,
    logger,
    mask_pg_url,
    normalize_pg_url,
    resolve_target_url,
)
from scripts.migration.migrate_identical_tables import IDENTICAL_TABLES

DIFFERING_TABLES: tuple[str, ...] = (
    "category",
    "sub_category",
    "documents",
    "sub_category_documents",
    "banner",
    "customer",
    "provider",
    "companies",
    "verify_documents",
    "service",
    "customers_service",
    "customer_service_details",
    "provider_payment_methods",
    "job_request",
    "booked_service",
    "service_offer",
    "payments",
    "wallet_transaction",
    "withdrawal_history",
    "service_tier_payment",
    "review_customer",
    "notification",
    "contact_messages",
)


async def main() -> int:
    import asyncpg

    parser = argparse.ArgumentParser(description="Read-only post-migration verification.")
    parser.add_argument("--source", help="Source Supabase Postgres URL.")
    parser.add_argument("--target", help="Target Postgres URL (overrides --target-env).")
    parser.add_argument(
        "--target-env",
        choices=("staging", "production"),
        default="staging",
        help="Target backend environment (default: staging).",
    )
    args = parser.parse_args()

    env = load_env_defaults()
    supa_url = args.source or env.get("SUPABASE_DATABASE_URL")
    tgt_url = resolve_target_url(env, args.target, args.target_env)
    if not supa_url or not tgt_url:
        logger.error("Both source and target database URLs must be set.")
        return 1

    logger.info("Verifying %s -> %s", mask_pg_url(supa_url), mask_pg_url(tgt_url))
    src = await asyncpg.connect(normalize_pg_url(supa_url), statement_cache_size=0, timeout=20)
    dst = await asyncpg.connect(normalize_pg_url(tgt_url), statement_cache_size=0, timeout=20)
    await src.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    await dst.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    try:
        print(f"{'Table':<30} {'Supabase':>10} {'Target':>10}")
        print("-" * 54)
        for tbl in (*IDENTICAL_TABLES, *DIFFERING_TABLES):
            sc = int(await src.fetchval(f'SELECT count(*) FROM "public"."{tbl}"'))
            tc = int(await dst.fetchval(f'SELECT count(*) FROM "public"."{tbl}"'))
            print(f"{tbl:<30} {sc:>10} {tc:>10}")

        auth_cnt = int(await src.fetchval("SELECT count(*) FROM auth.users"))
        users_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."users"'))
        likes_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."service_likes"'))
        conv_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."chat_conversations"'))
        part_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."chat_participants"'))
        msg_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."chat_messages"'))
        supa_chat_cnt = int(await src.fetchval('SELECT count(*) FROM "public"."chat"'))
        sub_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."subscriptions"'))
        rt_cnt = int(await dst.fetchval('SELECT count(*) FROM "public"."user_refresh_tokens"'))

        print("-" * 54)
        print(f"{'auth.users -> users':<30} {auth_cnt:>10} {users_cnt:>10}")
        print(f"{'service_likes':<30} {'-':>10} {likes_cnt:>10}")
        print(f"{'chat -> chat_messages':<30} {supa_chat_cnt:>10} {msg_cnt:>10}")
        print(f"{'chat_conversations':<30} {'-':>10} {conv_cnt:>10}")
        print(f"{'chat_participants':<30} {'-':>10} {part_cnt:>10}")
        print(f"{'subscriptions (preserved)':<30} {'-':>10} {sub_cnt:>10}")
        print(f"{'user_refresh_tokens':<30} {'-':>10} {rt_cnt:>10}")

        # Integrity checks on Staging
        bad_parts = await dst.fetchval(
            """
            SELECT count(*) FROM (
                SELECT cc.id
                FROM chat_conversations cc
                LEFT JOIN chat_participants cp ON cp.conversation_id = cc.id
                GROUP BY cc.id
                HAVING count(cp.user_id) <> 2
            ) t
            """
        )
        orphan_cust_uid = await dst.fetchval(
            "SELECT count(*) FROM customer c WHERE c.user_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = c.user_id)"
        )
        orphan_prov_uid = await dst.fetchval(
            "SELECT count(*) FROM provider p WHERE p.user_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = p.user_id)"
        )
        orphan_hnd_uid = await dst.fetchval(
            "SELECT count(*) FROM handyman h WHERE h.user_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = h.user_id)"
        )
        orphan_adm_uid = await dst.fetchval(
            "SELECT count(*) FROM admin a WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.id = a.user_id)"
        )
        print("\n=== Integrity Checks ===")
        print(f"  chat_conversations without 2 participants: {bad_parts}")
        print(f"  customer.user_id missing in users:        {orphan_cust_uid}")
        print(f"  provider.user_id missing in users:        {orphan_prov_uid}")
        print(f"  handyman.user_id missing in users:        {orphan_hnd_uid}")
        print(f"  admin.user_id missing in users:           {orphan_adm_uid}")
        return (
            0
            if (
                bad_parts == 0
                and orphan_cust_uid == 0
                and orphan_prov_uid == 0
                and orphan_hnd_uid == 0
                and orphan_adm_uid == 0
            )
            else 1
        )
    finally:
        await src.close()
        await dst.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
