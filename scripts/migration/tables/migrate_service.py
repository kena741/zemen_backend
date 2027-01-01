"""Migrate `service` (0017 snake_case normalization) and backfill `service_likes`."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    get_existing_ids,
    get_primary_key_columns,
    get_table_columns,
    load_user_remap,
    logger,
    make_base_parser,
    open_connections,
    parse_numeric,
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
) -> list[MigrationResult]:
    t0 = time.monotonic()
    user_remap = remap or load_user_remap()
    src_rows = await src_conn.fetch('SELECT * FROM "public"."service"')
    cust_rows = await src_conn.fetch('SELECT id, user_id FROM "public"."customer" WHERE user_id IS NOT NULL')
    customer_to_user = {r["id"]: r["user_id"] for r in cust_rows}

    valid_providers: set[UUID] | None = None
    valid_categories: set[UUID] | None = None
    valid_subcats: set[UUID] | None = None
    valid_users: set[UUID] | None = None
    before_service = 0
    before_likes = 0

    if dst_conn is not None:
        before_service = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."service"'))
        before_likes = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."service_likes"'))
        valid_providers = await get_existing_ids(dst_conn, "provider", "id")
        valid_categories = await get_existing_ids(dst_conn, "category", "id")
        valid_subcats = await get_existing_ids(dst_conn, "sub_category", "id")
        valid_users = await get_existing_ids(dst_conn, "users", "id")

    service_rows: list[dict[str, Any]] = []
    like_rows: list[dict[str, Any]] = []
    seen_likes: set[tuple[UUID, UUID]] = set()
    skipped_services = 0
    skipped_likes = 0

    for rec in src_rows:
        r = dict(rec)
        prov_id = r.get("provider_id")
        cat_id = r.get("categoryId")
        sub_id = r.get("subCategoryId")

        if (
            not dry_run
            and valid_providers is not None
            and valid_categories is not None
            and valid_subcats is not None
            and (
                prov_id not in valid_providers
                or cat_id not in valid_categories
                or sub_id not in valid_subcats
            )
        ):
            skipped_services += 1
            continue

        raw_img = r.get("serviceImage")
        if isinstance(raw_img, list):
            service_image = raw_img
        elif raw_img is None:
            service_image = []
        else:
            service_image = [raw_img]

        created_at = r.get("createdAt") or datetime.now(timezone.utc)
        service_rows.append(
            {
                "id": r["id"],
                "provider_id": prov_id,
                "service_name": r.get("serviceName") or "",
                "description": r.get("description"),
                "address": r.get("address"),
                "category_id": cat_id,
                "sub_category_id": sub_id,
                "type": str(r.get("type") or "fixed").strip().lower() or "fixed",
                "service_location_mode": (
                    str(r.get("serviceLocationMode") or "onsite").strip().lower() or "onsite"
                ),
                "price": r.get("price") if r.get("price") is not None else Decimal("0"),
                "discount": parse_numeric(r.get("discount"), default=None),
                "pre_payment": bool(r.get("prePayment")) if r.get("prePayment") is not None else False,
                "feature": bool(r.get("feature")) if r.get("feature") is not None else False,
                "status": bool(r.get("status")) if r.get("status") is not None else True,
                "active": bool(r.get("active")) if r.get("active") is not None else True,
                "slug": r.get("slug"),
                "service_image": service_image,
                "review_count": int(r.get("reviewCount") or 0),
                "review_sum": r.get("reviewSum") if r.get("reviewSum") is not None else Decimal("0"),
                "location": r.get("location"),
                "duration": r.get("duration"),
                "created_at": created_at,
                "is_archived": bool(r.get("isArchived")) if r.get("isArchived") is not None else False,
                "approved": bool(r.get("approved")) if r.get("approved") is not None else False,
                "allows_custom_offer": (
                    bool(r.get("allows_custom_offer"))
                    if r.get("allows_custom_offer") is not None
                    else False
                ),
                "pricing_type": r.get("pricing_type") or "ONE_TIME",
                "billing_interval": r.get("billing_interval"),
                "billing_interval_count": r.get("billing_interval_count"),
                "pre_payment_percent": r.get("prePaymentPercent"),
                "video": r.get("video"),
                "feature_requested_at": r.get("feature_requested_at"),
                "feature_requested_status": r.get("feature_requested_status"),
            }
        )

        # Backfill service_likes from Supabase `likedUser` array
        for raw_actor in r.get("likedUser") or []:
            actor_uuid = parse_uuid(raw_actor)
            if actor_uuid is None:
                skipped_likes += 1
                continue
            # Actor could be auth.users.id or customer.id
            candidate_uid = customer_to_user.get(actor_uuid, actor_uuid)
            resolved_uid = user_remap.resolve_customer(candidate_uid)
            if resolved_uid is None:
                skipped_likes += 1
                continue
            if not dry_run and valid_users is not None and resolved_uid not in valid_users:
                skipped_likes += 1
                continue
            pair = (r["id"], resolved_uid)
            if pair not in seen_likes:
                seen_likes.add(pair)
                like_rows.append(
                    {
                        "service_id": r["id"],
                        "user_id": resolved_uid,
                        "created_at": created_at,
                    }
                )

    if skipped_services:
        logger.warning("[service] Skipped %d service rows with missing FK target.", skipped_services)
    if skipped_likes:
        logger.warning("[service_likes] Skipped %d unresolvable likedUser entries.", skipped_likes)

    elapsed_svc = time.monotonic() - t0
    if dry_run or dst_conn is None:
        return [
            MigrationResult(
                table="service",
                source_count=len(src_rows),
                prepared_count=len(service_rows),
                skipped_count=skipped_services,
                before_count=before_service,
                after_count=before_service,
                elapsed_s=elapsed_svc,
            ),
            MigrationResult(
                table="service_likes (from likedUser)",
                source_count=len(like_rows) + skipped_likes,
                prepared_count=len(like_rows),
                skipped_count=skipped_likes,
                before_count=before_likes,
                after_count=before_likes,
                elapsed_s=0.0,
            ),
        ]

    dst_svc_cols = await get_table_columns(dst_conn, "service")
    pk_svc = await get_primary_key_columns(dst_conn, "service")
    svc_cols = [c for c in service_rows[0].keys() if c in dst_svc_cols] if service_rows else []

    if service_rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "service",
                svc_cols,
                pk_svc,
                dst_svc_cols,
                service_rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )
    after_service = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."service"'))

    t1 = time.monotonic()
    if like_rows:
        dst_like_cols = await get_table_columns(dst_conn, "service_likes")
        valid_services_after = await get_existing_ids(dst_conn, "service", "id")
        filtered_likes = [lr for lr in like_rows if lr["service_id"] in valid_services_after]
        if filtered_likes:
            async with dst_conn.transaction():
                await upsert_batch(
                    dst_conn,
                    "service_likes",
                    ["service_id", "user_id", "created_at"],
                    ["service_id", "user_id"],
                    dst_like_cols,
                    filtered_likes,
                    on_conflict="nothing",
                    batch_size=batch_size,
                )
    after_likes = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."service_likes"'))

    return [
        MigrationResult(
            table="service",
            source_count=len(src_rows),
            prepared_count=len(service_rows),
            skipped_count=skipped_services,
            before_count=before_service,
            after_count=after_service,
            elapsed_s=time.monotonic() - t0,
        ),
        MigrationResult(
            table="service_likes (from likedUser)",
            source_count=len(like_rows) + skipped_likes,
            prepared_count=len(like_rows),
            skipped_count=skipped_likes,
            before_count=before_likes,
            after_count=after_likes,
            elapsed_s=time.monotonic() - t1,
        ),
    ]


async def run(args) -> int:
    async with open_connections(args) as (src_conn, dst_conn, _env):
        results = await migrate(
            src_conn,
            dst_conn,
            dry_run=args.dry_run,
            on_conflict=args.on_conflict,
            batch_size=args.batch_size,
        )
    print_summary(results, args.dry_run)
    return 0


def main() -> int:
    args = make_base_parser("Migrate service and service_likes from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
