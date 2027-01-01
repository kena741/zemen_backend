"""Verify Staging DB URLs and HTTP reachability of migrated GCS objects.

Read-only verification:
1. Scans every `text`, `varchar`, `text[]`, `json`, and `jsonb` column in Staging
   `public` schema for remaining `supabase.co` URLs (separately reporting
   intentionally preserved `admin_activity_log.metadata` audit rows and known
   missing Supabase objects).
2. Verifies HTTP `200` on migrated `storage.googleapis.com` URLs recorded in
   `scripts/migration/state/storage_url_map.json`.

Usage:
    .venv/bin/python -m scripts.migration.storage.verify_storage
    .venv/bin/python -m scripts.migration.storage.verify_storage --http-sample 100
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

import httpx

from scripts.migration.storage.common import (
    EXCLUDED_AUDIT_COLUMNS,
    extract_supabase_storage_urls,
    get_storage_state_paths,
    logger,
    open_staging_db,
    resolve_db_urls,
)


async def scan_remaining_supabase_urls(stag_conn: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cols = await stag_conn.fetch(
        """
        SELECT table_name, column_name, data_type, udt_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND (
              data_type IN ('text', 'character varying', 'jsonb', 'json')
              OR udt_name IN ('_text', '_varchar')
          )
        ORDER BY table_name, ordinal_position
        """
    )

    active_remaining: list[dict[str, Any]] = []
    audit_preserved: list[dict[str, Any]] = []

    for c in cols:
        t, col, dt, udt = c["table_name"], c["column_name"], c["data_type"], c["udt_name"]
        if dt in ("text", "character varying"):
            expr = f'"{col}"'
        elif dt in ("jsonb", "json"):
            expr = f'"{col}"::text'
        else:
            expr = f'array_to_string("{col}", \'|\')'

        rows = await stag_conn.fetch(
            f'SELECT {expr} AS txt FROM public."{t}" WHERE {expr} ILIKE \'%supabase.co%\''
        )
        if not rows:
            continue

        urls = []
        for r in rows:
            urls.extend(extract_supabase_storage_urls(r["txt"] or ""))

        entry = {
            "table": t,
            "column": col,
            "rows": len(rows),
            "url_occurrences": len(urls),
            "unique_urls": len(set(urls)),
        }
        if (t, col) in EXCLUDED_AUDIT_COLUMNS:
            audit_preserved.append(entry)
        else:
            active_remaining.append(entry)

    return active_remaining, audit_preserved


async def check_gcs_http_urls(urls: list[str], concurrency: int) -> tuple[int, list[tuple[str, int | str]]]:
    sem = asyncio.Semaphore(concurrency)
    ok_count = 0
    failures: list[tuple[str, int | str]] = []
    lock = asyncio.Lock()

    async def _head(client: httpx.AsyncClient, url: str) -> None:
        nonlocal ok_count
        async with sem:
            try:
                resp = await client.head(url)
                if resp.status_code == 200:
                    async with lock:
                        ok_count += 1
                else:
                    async with lock:
                        failures.append((url, resp.status_code))
            except Exception as exc:
                async with lock:
                    failures.append((url, repr(exc)))

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        await asyncio.gather(*(_head(client, u) for u in urls))

    return ok_count, failures


async def run(args: argparse.Namespace) -> int:
    target_env = getattr(args, "target_env", "staging")
    paths = get_storage_state_paths(target_env, getattr(args, "state_dir", None))
    _, target_url, _ = resolve_db_urls(args.source, args.target, target_env)
    stag_conn = await open_staging_db(target_url)
    try:
        active_remaining, audit_preserved = await scan_remaining_supabase_urls(stag_conn)
    finally:
        await stag_conn.close()

    logger.info("=== Remaining `supabase.co` URLs in %s DB ===", target_env)
    if not active_remaining:
        logger.info("Non-audit tables: 0 remaining `supabase.co` URLs.")
    else:
        for item in active_remaining:
            logger.info(
                "  %s.%s: rows=%d, url_occurrences=%d, unique_urls=%d",
                item["table"],
                item["column"],
                item["rows"],
                item["url_occurrences"],
                item["unique_urls"],
            )

    for item in audit_preserved:
        logger.info(
            "  [PRESERVED AUDIT] %s.%s: rows=%d, url_occurrences=%d",
            item["table"],
            item["column"],
            item["rows"],
            item["url_occurrences"],
        )

    if paths.url_map.exists():
        with paths.url_map.open("r", encoding="utf-8") as f:
            url_map = json.load(f).get("by_key", {})
        all_gcs_urls = sorted({v["gcs_url"] for v in url_map.values()})
        check_urls = all_gcs_urls[: args.http_sample] if args.http_sample else all_gcs_urls
        logger.info("Checking HTTP HEAD on %d/%d migrated GCS URLs...", len(check_urls), len(all_gcs_urls))
        ok_count, failures = await check_gcs_http_urls(check_urls, args.concurrency)
        logger.info("GCS HTTP check: ok=%d, failed=%d", ok_count, len(failures))
        for u, err in failures[:20]:
            logger.warning("  GCS HTTP FAIL (%s): %s", err, u)
        if failures:
            return 1
    else:
        logger.info("Skipping GCS HTTP URL checks (%s does not exist yet).", paths.url_map)

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify target DB storage migration (read-only).")
    parser.add_argument("--source", help="Unused (kept for CLI consistency).")
    parser.add_argument("--target", help="Target Postgres URL (overrides --target-env)")
    parser.add_argument("--target-env", choices=("staging", "production"), default="staging", help="Target backend environment (default: staging).")
    parser.add_argument("--state-dir", help="State directory override.")
    parser.add_argument("--http-sample", type=int, default=0, help="Check first N migrated GCS URLs (0 = all).")
    parser.add_argument("--concurrency", type=int, default=16, help="Concurrent HTTP HEAD checks (default: 16).")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
