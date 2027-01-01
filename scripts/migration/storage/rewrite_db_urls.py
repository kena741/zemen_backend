"""Rewrite Supabase Storage URLs to migrated GCS URLs in Staging DB only.

Reads confirmed mappings from `scripts/migration/state/storage_url_map.json`
(produced by `migrate_objects.py`), updates all 17 target columns across 11
tables in Staging Postgres (`text`, `text[]`, and `jsonb`), leaves
`admin_activity_log.metadata`, `firebasestorage.googleapis.com` URLs, and
missing/dangling Supabase URLs untouched, and writes an audit log for rollback.

Supabase is NEVER touched by this script.

Usage:
    .venv/bin/python -m scripts.migration.storage.rewrite_db_urls --dry-run
    .venv/bin/python -m scripts.migration.storage.rewrite_db_urls
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.migration.storage.common import (
    SUPABASE_OBJECT_URL_RE,
    TARGET_COLUMNS,
    ColumnTarget,
    get_storage_state_paths,
    logger,
    open_staging_db,
    parse_supabase_storage_url,
    resolve_db_urls,
)


def _quote_ident(name: str) -> str:
    return f'"{name}"'


def _load_confirmed_url_map(path: Path) -> dict[tuple[str, str], str]:
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. Run `scripts.migration.storage.migrate_objects` first."
        )
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    by_key = data.get("by_key", {})
    mapping: dict[tuple[str, str], str] = {}
    for entry in by_key.values():
        mapping[(entry["supabase_bucket"], entry["supabase_path"])] = entry["gcs_url"]
    return mapping


def replace_urls_in_string(
    value: str,
    confirmed_map: dict[tuple[str, str], str],
    stats: dict[str, int],
) -> tuple[str, bool]:
    """Replace confirmed Supabase Storage URLs inside a string."""
    changed = False

    def _sub(match: Any) -> str:
        nonlocal changed
        raw_url = match.group(0)
        parsed = parse_supabase_storage_url(raw_url)
        if not parsed:
            return raw_url
        gcs_url = confirmed_map.get(parsed)
        if not gcs_url:
            stats["skipped_unmigrated_urls"] += 1
            return raw_url
        if raw_url != gcs_url:
            changed = True
            stats["urls_replaced"] += 1
        return gcs_url

    updated = SUPABASE_OBJECT_URL_RE.sub(_sub, value)
    return updated, changed


def replace_urls_in_json(
    node: Any,
    confirmed_map: dict[tuple[str, str], str],
    stats: dict[str, int],
) -> tuple[Any, bool]:
    """Recursively replace confirmed Supabase URLs inside parsed JSON."""
    if isinstance(node, str):
        return replace_urls_in_string(node, confirmed_map, stats)
    if isinstance(node, list):
        changed = False
        new_list = []
        for item in node:
            new_item, item_changed = replace_urls_in_json(item, confirmed_map, stats)
            new_list.append(new_item)
            changed = changed or item_changed
        return (new_list, True) if changed else (node, False)
    if isinstance(node, dict):
        changed = False
        new_dict = {}
        for k, v in node.items():
            new_v, v_changed = replace_urls_in_json(v, confirmed_map, stats)
            new_dict[k] = new_v
            changed = changed or v_changed
        return (new_dict, True) if changed else (node, False)
    return node, False


async def process_column(
    stag_conn: Any,
    target: ColumnTarget,
    confirmed_map: dict[tuple[str, str], str],
    dry_run: bool,
    log_entries: list[dict[str, Any]],
) -> dict[str, int]:
    """Scan and optionally update one target column inside a transaction."""
    stats = {"rows_scanned": 0, "rows_updated": 0, "urls_replaced": 0, "skipped_unmigrated_urls": 0}
    tbl = _quote_ident(target.table)
    col = _quote_ident(target.column)

    if target.col_type == "text":
        where = f"{col} ILIKE '%supabase.co%'"
        select_expr = col
    elif target.col_type == "text[]":
        where = f"array_to_string({col}, '|') ILIKE '%supabase.co%'"
        select_expr = col
    else:
        where = f"{col}::text ILIKE '%supabase.co%'"
        select_expr = f"{col}::text"

    rows = await stag_conn.fetch(
        f"SELECT id::text AS pk, id AS raw_pk, {select_expr} AS val FROM public.{tbl} WHERE {where}"
    )
    stats["rows_scanned"] = len(rows)

    updates: list[tuple[Any, Any]] = []
    for r in rows:
        old_val = r["val"]
        if old_val is None:
            continue

        if target.col_type == "text":
            new_val, changed = replace_urls_in_string(old_val, confirmed_map, stats)
        elif target.col_type == "text[]":
            changed = False
            new_arr = []
            for elem in old_val:
                if elem is None:
                    new_arr.append(None)
                else:
                    new_elem, elem_changed = replace_urls_in_string(elem, confirmed_map, stats)
                    new_arr.append(new_elem)
                    changed = changed or elem_changed
            new_val = new_arr
        else:
            parsed_json = json.loads(old_val)
            new_obj, changed = replace_urls_in_json(parsed_json, confirmed_map, stats)
            new_val = json.dumps(new_obj, ensure_ascii=False)

        if changed:
            stats["rows_updated"] += 1
            updates.append((new_val, r["raw_pk"]))
            log_entries.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "table": target.table,
                    "column": target.column,
                    "id": r["pk"],
                    "old_value": old_val if target.col_type != "jsonb" else json.loads(old_val),
                    "new_value": new_val if target.col_type != "jsonb" else json.loads(new_val),
                }
            )

    if updates and not dry_run:
        cast = "::jsonb" if target.col_type == "jsonb" else ""
        sql = f"UPDATE public.{tbl} SET {col} = $1{cast} WHERE id = $2"
        async with stag_conn.transaction():
            await stag_conn.executemany(sql, updates)

    return stats


async def run(args: argparse.Namespace) -> int:
    target_env = getattr(args, "target_env", "staging")
    paths = get_storage_state_paths(target_env, getattr(args, "state_dir", None))
    _, target_url, _ = resolve_db_urls(args.source, args.target, target_env)
    confirmed_map = _load_confirmed_url_map(paths.url_map)
    logger.info("Loaded %d confirmed migrated object mappings from %s", len(confirmed_map), paths.url_map)

    targets = [
        t for t in TARGET_COLUMNS if not args.table or t.table in set(args.table)
    ]
    if not targets:
        raise RuntimeError(f"No matching target tables for --table={args.table}")

    stag_conn = await open_staging_db(target_url)
    total_rows_updated = 0
    total_urls_replaced = 0
    total_skipped = 0
    log_entries: list[dict[str, Any]] = []

    try:
        for target in targets:
            col_stats = await process_column(
                stag_conn=stag_conn,
                target=target,
                confirmed_map=confirmed_map,
                dry_run=args.dry_run,
                log_entries=log_entries,
            )
            total_rows_updated += col_stats["rows_updated"]
            total_urls_replaced += col_stats["urls_replaced"]
            total_skipped += col_stats["skipped_unmigrated_urls"]
            logger.info(
                "%s.%s (%s): scanned=%d, %s=%d, urls_replaced=%d, skipped_unmigrated=%d",
                target.table,
                target.column,
                target.col_type,
                col_stats["rows_scanned"],
                "would_update" if args.dry_run else "updated",
                col_stats["rows_updated"],
                col_stats["urls_replaced"],
                col_stats["skipped_unmigrated_urls"],
            )
    finally:
        await stag_conn.close()

    if not args.dry_run and log_entries:
        paths.rewrite_log.parent.mkdir(parents=True, exist_ok=True)
        with paths.rewrite_log.open("a", encoding="utf-8") as f:
            for entry in log_entries:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        logger.info("Appended %d row changes to %s", len(log_entries), paths.rewrite_log)

    logger.info(
        "%s summary: rows=%d, urls_replaced=%d, skipped_unmigrated=%d",
        "DRY RUN" if args.dry_run else "DB REWRITE",
        total_rows_updated,
        total_urls_replaced,
        total_skipped,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rewrite migrated Supabase Storage URLs to GCS URLs in Staging DB only."
    )
    parser.add_argument("--source", help="Unused (kept for CLI consistency; Supabase is never modified).")
    parser.add_argument("--target", help="Target Postgres URL (overrides --target-env)")
    parser.add_argument("--target-env", choices=("staging", "production"), default="staging", help="Target backend environment (default: staging).")
    parser.add_argument("--state-dir", help="State directory override.")
    parser.add_argument("--table", action="append", help="Limit rewrite to specific table name(s).")
    parser.add_argument("--dry-run", action="store_true", help="Compute changes without writing to Staging DB.")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
