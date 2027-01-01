"""Single migration script for the 17 Supabase tables with no structural schema differences.

Tables covered (in dependency order):
- Admin & RBAC: admin_role, admin, admin_activity_log
- Config & Reference: languages, currencies, country_tax, app_settings, mobile_app_config, coupon
- Operations: handyman (omits legacy `password` column)
- Content & Marketing: blog_post, blog_comment, blog_like,
  marketing_tracker_sheet, marketing_tracker_column, marketing_tracker_row, activities
"""

from __future__ import annotations

import asyncio

from typing import Any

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

IDENTICAL_TABLES: tuple[str, ...] = (
    "admin_role",
    "admin",
    "admin_activity_log",
    "languages",
    "currencies",
    "country_tax",
    "app_settings",
    "mobile_app_config",
    "coupon",
    "handyman",
    "blog_post",
    "blog_comment",
    "blog_like",
    "marketing_tracker_sheet",
    "marketing_tracker_column",
    "marketing_tracker_row",
    "activities",
)

IGNORED_COLS: dict[str, set[str]] = {
    "handyman": {"password"},
}

# Tables that have non-PK unique indexes (e.g. admin_role.slug, blog_post.slug)
ANY_UNIQUE_CONFLICT_TABLES: set[str] = {
    "admin_role",
    "blog_post",
}


def build_row_transforms(remap: UserRemap) -> dict[str, Any]:
    def _remap_admin(row: dict[str, Any]) -> dict[str, Any]:
        row["user_id"] = remap.resolve_admin(row.get("user_id"))
        return row

    def _remap_handyman(row: dict[str, Any]) -> dict[str, Any]:
        if row.get("user_id") is not None:
            row["user_id"] = remap.resolve_handyman(row.get("user_id"))
        return row

    return {
        "admin": _remap_admin,
        "handyman": _remap_handyman,
    }


async def run(args) -> int:
    selected = (
        [t.strip() for t in args.tables.split(",") if t.strip()]
        if getattr(args, "tables", None)
        else list(IDENTICAL_TABLES)
    )
    unknown = [t for t in selected if t not in IDENTICAL_TABLES]
    if unknown:
        logger.error("Unknown or non-identical table(s): %s", ", ".join(unknown))
        return 1

    state_dir = resolve_state_dir(getattr(args, "target_env", "staging"), getattr(args, "state_dir", None))
    remap = load_user_remap(state_dir / "user_id_remap.json")
    transforms = build_row_transforms(remap)
    results: list[MigrationResult] = []
    async with open_connections(args) as (src_conn, dst_conn, _env):
        for table in selected:
            logger.info("Migrating identical table '%s' (dry_run=%s)...", table, args.dry_run)
            res = await migrate_simple_table(
                src_conn,
                dst_conn,
                table,
                dry_run=args.dry_run,
                on_conflict=args.on_conflict,
                batch_size=args.batch_size,
                ignored_cols=IGNORED_COLS.get(table),
                any_unique_conflict=(table in ANY_UNIQUE_CONFLICT_TABLES),
                row_transform=transforms.get(table),
            )
            results.append(res)

    print_summary(results, args.dry_run)
    return 0


def main() -> int:
    parser = make_base_parser("Migrate all identical-schema tables from Supabase to Staging.")
    parser.add_argument(
        "--tables",
        help="Optional comma-separated subset of identical tables to migrate.",
    )
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
