"""Orchestrator to run the identical-tables script and all per-table scripts in dependency order."""

from __future__ import annotations

import asyncio
import time

from scripts.migration.common import (
    MigrationResult,
    UserRemap,
    load_user_remap,
    logger,
    make_base_parser,
    migrate_simple_table,
    open_connections,
    print_summary,
    resolve_state_dir,
)
from scripts.migration.migrate_identical_tables import (
    ANY_UNIQUE_CONFLICT_TABLES,
    IDENTICAL_TABLES,
    IGNORED_COLS as IDENTICAL_IGNORED_COLS,
    build_row_transforms as build_identical_transforms,
)
from scripts.migration.tables import (
    migrate_banner,
    migrate_booked_service,
    migrate_category,
    migrate_chat,
    migrate_companies,
    migrate_contact_messages,
    migrate_customer,
    migrate_customer_service_details,
    migrate_customers_service,
    migrate_documents,
    migrate_job_request,
    migrate_notification,
    migrate_payments,
    migrate_provider,
    migrate_provider_payment_methods,
    migrate_review_customer,
    migrate_service,
    migrate_service_offer,
    migrate_service_tier_payment,
    migrate_sub_category,
    migrate_sub_category_documents,
    migrate_users,
    migrate_verify_documents,
    migrate_wallet_transaction,
    migrate_withdrawal_history,
)

# Execution order respects all Staging FKs:
# users -> identical_tables (includes admin_role, admin, handyman, coupon, etc.)
# -> Phase 1 (catalog/identity) -> Phase 2 (services) -> Phase 3 (bookings/finance) -> Phase 4 (social/chat)
ORDERED_STEPS: tuple[str, ...] = (
    "users",
    "identical",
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
    "chat",
    "contact_messages",
)


async def run(args) -> int:
    selected = (
        [s.strip() for s in args.only.split(",") if s.strip()]
        if args.only
        else list(ORDERED_STEPS)
    )
    if args.skip_identical:
        selected = [s for s in selected if s != "identical"]

    unknown = [s for s in selected if s not in ORDERED_STEPS]
    if unknown:
        logger.error("Unknown step(s): %s. Valid: %s", ", ".join(unknown), ", ".join(ORDERED_STEPS))
        return 1

    results: list[MigrationResult] = []
    failed: list[str] = []
    t_all = time.monotonic()

    state_dir = resolve_state_dir(getattr(args, "target_env", "staging"), getattr(args, "state_dir", None))
    remap_path = state_dir / "user_id_remap.json"

    async with open_connections(args) as (src_conn, dst_conn, env):
        remap: UserRemap = load_user_remap(remap_path)

        for step in selected:
            logger.info("=== Running step: %s (dry_run=%s) ===", step, args.dry_run)
            try:
                if step == "users":
                    res, remap = await migrate_users.migrate(
                        src_conn,
                        dst_conn,
                        env,
                        dry_run=args.dry_run,
                        on_conflict=args.on_conflict,
                        batch_size=args.batch_size,
                        orphan_policy=args.orphan_auth_policy,
                        remap_path=remap_path,
                    )
                    results.append(res)
                elif step == "identical":
                    identical_transforms = build_identical_transforms(remap)
                    for tbl in IDENTICAL_TABLES:
                        results.append(
                            await migrate_simple_table(
                                src_conn,
                                dst_conn,
                                tbl,
                                dry_run=args.dry_run,
                                on_conflict=args.on_conflict,
                                batch_size=args.batch_size,
                                ignored_cols=IDENTICAL_IGNORED_COLS.get(tbl),
                                any_unique_conflict=(tbl in ANY_UNIQUE_CONFLICT_TABLES),
                                row_transform=identical_transforms.get(tbl),
                            )
                        )
                elif step == "category":
                    results.append(await migrate_category.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "sub_category":
                    results.append(await migrate_sub_category.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "documents":
                    results.append(await migrate_documents.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "sub_category_documents":
                    results.append(await migrate_sub_category_documents.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "banner":
                    results.append(await migrate_banner.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "customer":
                    results.append(await migrate_customer.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "provider":
                    results.append(await migrate_provider.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "companies":
                    results.append(await migrate_companies.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "verify_documents":
                    results.append(await migrate_verify_documents.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "service":
                    results.extend(await migrate_service.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "customers_service":
                    results.append(await migrate_customers_service.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "customer_service_details":
                    results.append(await migrate_customer_service_details.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "provider_payment_methods":
                    results.append(await migrate_provider_payment_methods.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "job_request":
                    results.append(await migrate_job_request.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "booked_service":
                    results.append(await migrate_booked_service.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "service_offer":
                    results.append(await migrate_service_offer.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "payments":
                    results.append(await migrate_payments.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "wallet_transaction":
                    results.append(await migrate_wallet_transaction.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "withdrawal_history":
                    results.append(await migrate_withdrawal_history.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "service_tier_payment":
                    results.append(await migrate_service_tier_payment.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "review_customer":
                    results.append(await migrate_review_customer.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
                elif step == "notification":
                    results.append(await migrate_notification.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "chat":
                    results.extend(await migrate_chat.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size, remap=remap))
                elif step == "contact_messages":
                    results.append(await migrate_contact_messages.migrate(src_conn, dst_conn, dry_run=args.dry_run, on_conflict=args.on_conflict, batch_size=args.batch_size))
            except Exception as exc:
                logger.exception("Step '%s' FAILED: %s", step, exc)
                failed.append(step)
                results.append(
                    MigrationResult(
                        table=step,
                        source_count=0,
                        prepared_count=0,
                        skipped_count=0,
                        before_count=0,
                        after_count=0,
                        elapsed_s=0.0,
                        status="FAILED",
                    )
                )
                if not args.continue_on_error:
                    print_summary(results, args.dry_run)
                    return 1

    print_summary(results, args.dry_run)
    logger.info("Total elapsed: %.2fs", time.monotonic() - t_all)
    if failed:
        logger.error("Failed steps: %s", ", ".join(failed))
        return 1
    return 0


def main() -> int:
    parser = make_base_parser("Run all Supabase -> Staging migration scripts in dependency order.")
    parser.add_argument(
        "--only",
        help="Comma-separated list of steps to run (e.g. users,customer,provider).",
    )
    parser.add_argument(
        "--skip-identical",
        action="store_true",
        help="Skip the identical-tables step.",
    )
    parser.add_argument(
        "--orphan-auth-policy",
        choices=("skip", "customer"),
        default="skip",
        help="How to handle auth.users without a customer/provider profile (default: skip).",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Continue remaining steps if one fails.",
    )
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
