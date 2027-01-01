"""Migrate `booked_service` (0018 camelCase -> snake_case normalization, drops snapshots, guards FKs)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import asyncpg

from scripts.migration.common import (
    MigrationResult,
    fetch_all_paginated,
    get_existing_ids,
    get_primary_key_columns,
    get_table_columns,
    logger,
    make_base_parser,
    open_connections,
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
) -> MigrationResult:
    t0 = time.monotonic()
    src_rows = await fetch_all_paginated(src_conn, "booked_service", page_size=min(batch_size, 100))

    valid_providers: set[UUID] | None = None
    valid_customers: set[UUID] | None = None
    valid_services: set[UUID] | None = None
    valid_handymen: set[UUID] | None = None
    before_count = 0

    if dst_conn is not None:
        before_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."booked_service"'))
        valid_providers = await get_existing_ids(dst_conn, "provider", "id")
        valid_customers = await get_existing_ids(dst_conn, "customer", "id")
        valid_services = await get_existing_ids(dst_conn, "service", "id")
        valid_handymen = await get_existing_ids(dst_conn, "handyman", "id")

    rows: list[dict[str, Any]] = []
    skipped = 0
    for rec in src_rows:
        r = dict(rec)
        prov_id = r.get("provider_id")
        if not dry_run and valid_providers is not None and prov_id not in valid_providers:
            skipped += 1
            continue

        cust_id = r.get("customer_id")
        svc_id = r.get("service_id")
        hnd_id = r.get("handyman_id")
        if not dry_run and dst_conn is not None:
            if cust_id is not None and cust_id not in (valid_customers or set()):
                cust_id = None
            if svc_id is not None and svc_id not in (valid_services or set()):
                svc_id = None
            if hnd_id is not None and hnd_id not in (valid_handymen or set()):
                hnd_id = None

        now = datetime.now(timezone.utc)
        rows.append(
            {
                "id": r["id"],
                "provider_id": prov_id,
                "customer_id": cust_id,
                "service_id": svc_id,
                "handyman_id": hnd_id,
                "service_name": r.get("serviceName"),
                "price": r.get("price"),
                "discount": r.get("discount"),
                "total_amount": r.get("totalAmount"),
                "sub_total": r.get("subTotal"),
                "tax_list": r.get("taxList") if r.get("taxList") is not None else [],
                "quantity": r.get("quantity") if r.get("quantity") is not None else 1,
                "booking_date": r.get("bookingDate") or r.get("createdAt") or now,
                "payment_completed": bool(r.get("paymentCompleted")),
                "pre_payment_extra_charge_payment": bool(r.get("prePaymentExtraChargePayment")),
                "post_job_payment": bool(r.get("postJobPayment")),
                "provider_myself": bool(r.get("providerMySelf")),
                "description": r.get("description"),
                "service_image": r.get("serviceImage"),
                "created_at": r.get("createdAt") or now,
                "booking_address": r.get("bookingAddress"),
                "service_details": r.get("serviceDetails"),
                "payment_type": r.get("paymentType"),
                "payment_status": r.get("payment_status") or "pending_payment",
                "status": r.get("status"),
                "reason": r.get("reason"),
                "is_archived": bool(r.get("is_archived")),
                "current_period_start": r.get("currentPeriodStart"),
                "current_period_end": r.get("currentPeriodEnd"),
                "next_cycle_due": bool(r.get("nextCycleDue")),
                "service_proof": r.get("service_proof"),
                "service_proof_updated_at": r.get("service_proof_updated_at"),
                "admin_commission": r.get("adminCommission"),
                "otp": r.get("otp"),
                "start_time": r.get("startTime"),
                "end_time": r.get("endTime"),
                "hold_time": r.get("holdTime"),
                "extra_charge_amount": r.get("extraChargeAmount"),
                "extra_charge_gst": r.get("extraChargeGst"),
                "extra_charge_model": r.get("extraChargeModel"),
                "post_job": r.get("postJob"),
                "coupon": r.get("coupon"),
                "archive_note": r.get("archive_note"),
                "admin_note": r.get("admin_note"),
                "next_cycle_notified_at": r.get("nextCycleNotifiedAt"),
                "clearance_meta": r.get("clearanceMeta"),
                "hire_stage": r.get("hire_stage"),
                "testing_started_at": r.get("testing_started_at"),
                "testing_ends_at": r.get("testing_ends_at"),
                "hire_cancelled_from": r.get("hire_cancelled_from"),
                "needs_discussion": r.get("needs_discussion"),
            }
        )

    if skipped:
        logger.warning("[booked_service] Skipped %d rows with missing provider FK.", skipped)

    if dry_run or dst_conn is None:
        return MigrationResult(
            table="booked_service",
            source_count=len(src_rows),
            prepared_count=len(rows),
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, "booked_service")
    pk_cols = await get_primary_key_columns(dst_conn, "booked_service")
    cols = [c for c in rows[0].keys() if c in dst_cols] if rows else []

    if rows:
        async with dst_conn.transaction():
            await upsert_batch(
                dst_conn,
                "booked_service",
                cols,
                pk_cols,
                dst_cols,
                rows,
                on_conflict=on_conflict,
                batch_size=batch_size,
            )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."booked_service"'))
    return MigrationResult(
        table="booked_service",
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
    args = make_base_parser("Migrate booked_service from Supabase to Staging.").parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
