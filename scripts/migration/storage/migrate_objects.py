"""Download objects from Supabase Storage (read-only) and upload to GCS.

Reads `storage.buckets` and `storage.objects` from Supabase Postgres in a
READ ONLY session, cross-references Staging DB columns to identify referenced vs
unreferenced vs missing objects, downloads bytes from Supabase Storage via HTTP GET,
and uploads to GCS (`zemen_services`) preserving original folder prefixes.

Usage:
    .venv/bin/python -m scripts.migration.storage.migrate_objects --dry-run
    .venv/bin/python -m scripts.migration.storage.migrate_objects
"""

from __future__ import annotations

import argparse
import asyncio
import json
import mimetypes
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from scripts.migration.storage.common import (
    TARGET_COLUMNS,
    TRANSFER_STATE_PATH,
    build_gcs_client,
    build_gcs_public_url,
    extract_supabase_storage_urls,
    get_storage_state_paths,
    logger,
    map_supabase_object_to_gcs,
    open_readonly_supabase,
    open_staging_db,
    parse_supabase_storage_url,
    resolve_db_urls,
)


def _quote_ident(name: str) -> str:
    return f'"{name}"'


async def scan_staging_referenced_urls(stag_conn: Any) -> dict[tuple[str, str], list[dict[str, str]]]:
    """Scan all TARGET_COLUMNS in Staging DB and map (bucket, unquoted_path) -> refs."""
    refs: dict[tuple[str, str], list[dict[str, str]]] = {}
    for target in TARGET_COLUMNS:
        tbl = _quote_ident(target.table)
        col = _quote_ident(target.column)
        if target.col_type == "text":
            expr = col
            rows = await stag_conn.fetch(
                f"SELECT id::text AS pk, {expr} AS val FROM public.{tbl} WHERE {expr} ILIKE '%supabase.co%'"
            )
            texts_by_pk = [(r["pk"], r["val"] or "") for r in rows]
        elif target.col_type == "text[]":
            rows = await stag_conn.fetch(
                f"SELECT id::text AS pk, unnest({col}) AS val FROM public.{tbl} "
                f"WHERE array_to_string({col}, '|') ILIKE '%supabase.co%'"
            )
            texts_by_pk = [(r["pk"], r["val"] or "") for r in rows]
        else:
            rows = await stag_conn.fetch(
                f"SELECT id::text AS pk, {col}::text AS val FROM public.{tbl} "
                f"WHERE {col}::text ILIKE '%supabase.co%'"
            )
            texts_by_pk = [(r["pk"], r["val"] or "") for r in rows]

        for pk, val in texts_by_pk:
            for url in extract_supabase_storage_urls(val):
                parsed = parse_supabase_storage_url(url)
                if not parsed:
                    continue
                refs.setdefault(parsed, []).append(
                    {
                        "table": target.table,
                        "column": target.column,
                        "row_id": pk,
                        "url": url,
                    }
                )
    return refs


def _load_transfer_state(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return dict(data.get("objects", {}))


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    tmp.replace(path)


async def run(args: argparse.Namespace) -> int:
    target_env = getattr(args, "target_env", "staging")
    paths = get_storage_state_paths(target_env, getattr(args, "state_dir", None))
    source_url, target_url, env = resolve_db_urls(args.source, args.target, target_env)
    supa_base_url = env.get("SUPABASE_URL", "").rstrip("/")
    supa_service_key = env.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not supa_base_url:
        raise RuntimeError("Missing SUPABASE_URL in environment.")

    paths.state_dir.mkdir(parents=True, exist_ok=True)

    supa_conn = await open_readonly_supabase(source_url)
    stag_conn = await open_staging_db(target_url)
    try:
        buckets = {
            r["id"]: bool(r["public"])
            for r in await supa_conn.fetch("SELECT id, public FROM storage.buckets")
        }
        objects_query = """
            SELECT id::text AS id,
                   bucket_id,
                   name,
                   metadata->>'mimetype' AS mimetype,
                   (metadata->>'size')::bigint AS size,
                   metadata->>'eTag' AS etag
            FROM storage.objects
            ORDER BY bucket_id, name
        """
        storage_rows = await supa_conn.fetch(objects_query)
        referenced_map = await scan_staging_referenced_urls(stag_conn)
    finally:
        await supa_conn.close()
        await stag_conn.close()

    existing_keys = {(r["bucket_id"], r["name"]) for r in storage_rows}

    # Record DB URLs referencing files that already do not exist in Supabase storage.objects
    missing_entries = []
    for (bucket, obj_path), occurrences in sorted(referenced_map.items()):
        if (bucket, obj_path) not in existing_keys:
            missing_entries.append(
                {
                    "bucket_id": bucket,
                    "object_path": obj_path,
                    "occurrences": len(occurrences),
                    "sample_refs": occurrences[:5],
                }
            )
    _save_json(
        paths.missing_objects,
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "note": f"URLs referenced in {target_env} DB target columns whose object does not exist in Supabase storage.objects (left untouched).",
            "total_missing_unique_objects": len(missing_entries),
            "missing": missing_entries,
        },
    )

    # Build manifest items
    manifest_items: list[dict[str, Any]] = []
    for r in storage_rows:
        supa_bucket = r["bucket_id"]
        supa_name = r["name"]
        if args.bucket and supa_bucket not in args.bucket:
            continue
        is_referenced = (supa_bucket, supa_name) in referenced_map
        if args.referenced_only and not is_referenced:
            continue

        gcs_bucket, gcs_path = map_supabase_object_to_gcs(supa_bucket, supa_name)
        gcs_url = build_gcs_public_url(gcs_bucket, gcs_path)
        is_public = buckets.get(supa_bucket, False)
        encoded_supa_path = quote(supa_name.lstrip("/"), safe="/")
        if is_public:
            download_url = f"{supa_base_url}/storage/v1/object/public/{supa_bucket}/{encoded_supa_path}"
        else:
            download_url = f"{supa_base_url}/storage/v1/object/authenticated/{supa_bucket}/{encoded_supa_path}"

        guessed_mime, _ = mimetypes.guess_type(supa_name)
        content_type = r["mimetype"] or guessed_mime or "application/octet-stream"

        manifest_items.append(
            {
                "key": f"{supa_bucket}/{supa_name}",
                "supabase_id": r["id"],
                "supabase_bucket": supa_bucket,
                "supabase_path": supa_name,
                "supabase_public": is_public,
                "download_url": download_url,
                "gcs_bucket": gcs_bucket,
                "gcs_path": gcs_path,
                "gcs_url": gcs_url,
                "content_type": content_type,
                "size": int(r["size"]) if r["size"] is not None else None,
                "referenced_in_staging": is_referenced,
            }
        )

    if args.limit is not None:
        manifest_items = manifest_items[: args.limit]

    total_bytes = sum(item["size"] or 0 for item in manifest_items)
    _save_json(
        paths.manifest,
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_objects": len(manifest_items),
            "total_bytes": total_bytes,
            "missing_in_supabase_storage": len(missing_entries),
            "items": manifest_items,
        },
    )

    logger.info(
        "Manifest prepared: %d objects (%.2f MB), %d missing DB refs logged to %s",
        len(manifest_items),
        total_bytes / (1024 * 1024),
        len(missing_entries),
        paths.missing_objects,
    )

    if args.dry_run:
        gcs_client, auth_mode = build_gcs_client()
        logger.info("DRY RUN GCS client ready via %s (project=%s)", auth_mode, gcs_client.project)
        # Non-destructive check of destination prefix access (reads max 1 blob metadata)
        sample_bucket = gcs_client.bucket("zemen_services")
        _ = list(sample_bucket.list_blobs(max_results=1))
        logger.info("DRY RUN verified read access to gs://zemen_services. No objects uploaded.")
        return 0

    gcs_client, auth_mode = build_gcs_client()
    logger.info("GCS client initialized via %s (project=%s)", auth_mode, gcs_client.project)

    transfer_state = (
        _load_transfer_state(paths.transfer_state)
        if paths.transfer_state.exists()
        else _load_transfer_state(TRANSFER_STATE_PATH)
    )
    url_map: dict[str, dict[str, str]] = {}
    state_lock = asyncio.Lock()
    sem = asyncio.Semaphore(args.concurrency)

    stats = {"uploaded": 0, "skipped_state": 0, "skipped_existing_gcs": 0, "failed": 0}
    processed = 0

    auth_headers = (
        {"apikey": supa_service_key, "Authorization": f"Bearer {supa_service_key}"}
        if supa_service_key
        else {}
    )

    async def process_item(http: httpx.AsyncClient, item: dict[str, Any]) -> None:
        nonlocal processed
        key = item["key"]

        prev = transfer_state.get(key)
        if not args.force and prev and prev.get("status") in {"uploaded", "skipped_existing_gcs"}:
            async with state_lock:
                stats["skipped_state"] += 1
                url_map[key] = {
                    "supabase_bucket": item["supabase_bucket"],
                    "supabase_path": item["supabase_path"],
                    "gcs_bucket": item["gcs_bucket"],
                    "gcs_path": item["gcs_path"],
                    "gcs_url": item["gcs_url"],
                }
                processed += 1
            return

        async with sem:
            try:
                bucket_obj = gcs_client.bucket(item["gcs_bucket"])
                blob = bucket_obj.blob(item["gcs_path"])

                def _check_gcs_exists() -> int | None:
                    if blob.exists(client=gcs_client):
                        blob.reload(client=gcs_client)
                        return blob.size
                    return None

                if not args.force:
                    existing_size = await asyncio.to_thread(_check_gcs_exists)
                    if existing_size is not None and (
                        item["size"] is None or existing_size == item["size"]
                    ):
                        record = {
                            "status": "skipped_existing_gcs",
                            "gcs_bucket": item["gcs_bucket"],
                            "gcs_path": item["gcs_path"],
                            "gcs_url": item["gcs_url"],
                            "size": existing_size,
                            "updated_at": datetime.now(timezone.utc).isoformat(),
                        }
                        async with state_lock:
                            transfer_state[key] = record
                            url_map[key] = {
                                "supabase_bucket": item["supabase_bucket"],
                                "supabase_path": item["supabase_path"],
                                "gcs_bucket": item["gcs_bucket"],
                                "gcs_path": item["gcs_path"],
                                "gcs_url": item["gcs_url"],
                            }
                            stats["skipped_existing_gcs"] += 1
                            processed += 1
                        return

                # Download from Supabase Storage (READ ONLY HTTP GET)
                headers = {} if item["supabase_public"] else auth_headers
                resp = await http.get(item["download_url"], headers=headers)
                if resp.status_code in (400, 401, 403, 404) and auth_headers and item["supabase_public"]:
                    # Fallback to authenticated endpoint if public bucket access failed
                    fallback_url = item["download_url"].replace("/object/public/", "/object/authenticated/", 1)
                    resp = await http.get(fallback_url, headers=auth_headers)
                resp.raise_for_status()
                data = resp.content

                def _upload() -> None:
                    blob.upload_from_string(data, content_type=item["content_type"], client=gcs_client)

                await asyncio.to_thread(_upload)
                record = {
                    "status": "uploaded",
                    "gcs_bucket": item["gcs_bucket"],
                    "gcs_path": item["gcs_path"],
                    "gcs_url": item["gcs_url"],
                    "size": len(data),
                    "content_type": item["content_type"],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                async with state_lock:
                    transfer_state[key] = record
                    url_map[key] = {
                        "supabase_bucket": item["supabase_bucket"],
                        "supabase_path": item["supabase_path"],
                        "gcs_bucket": item["gcs_bucket"],
                        "gcs_path": item["gcs_path"],
                        "gcs_url": item["gcs_url"],
                    }
                    stats["uploaded"] += 1
                    processed += 1
                    if processed % 100 == 0:
                        _save_json(paths.transfer_state, {"objects": transfer_state})
                        logger.info(
                            "Progress: %d/%d | uploaded=%d skipped_gcs=%d skipped_state=%d failed=%d",
                            processed,
                            len(manifest_items),
                            stats["uploaded"],
                            stats["skipped_existing_gcs"],
                            stats["skipped_state"],
                            stats["failed"],
                        )
            except Exception as exc:
                async with state_lock:
                    transfer_state[key] = {
                        "status": "failed",
                        "error": repr(exc),
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    }
                    stats["failed"] += 1
                    processed += 1
                logger.warning("Failed %s: %r", key, exc)

    timeout = httpx.Timeout(connect=15.0, read=120.0, write=60.0, pool=30.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as http:
        await asyncio.gather(*(process_item(http, item) for item in manifest_items))

    _save_json(
        paths.transfer_state,
        {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "stats": stats,
            "objects": transfer_state,
        },
    )
    _save_json(
        paths.url_map,
        {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "total_mapped": len(url_map),
            "by_key": url_map,
        },
    )

    logger.info(
        "Transfer complete: total=%d uploaded=%d skipped_existing_gcs=%d skipped_state=%d failed=%d",
        len(manifest_items),
        stats["uploaded"],
        stats["skipped_existing_gcs"],
        stats["skipped_state"],
        stats["failed"],
    )
    return 1 if stats["failed"] else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate objects from Supabase Storage (read-only) to GCS."
    )
    parser.add_argument("--source", help="Supabase Postgres URL (default: SUPABASE_DATABASE_URL)")
    parser.add_argument("--target", help="Target Postgres URL (overrides --target-env)")
    parser.add_argument("--target-env", choices=("staging", "production"), default="staging", help="Target backend environment (default: staging).")
    parser.add_argument("--state-dir", help="State directory override.")
    parser.add_argument("--dry-run", action="store_true", help="Build manifest and check GCS access without uploading.")
    parser.add_argument("--referenced-only", action="store_true", help="Only migrate objects referenced by Staging DB.")
    parser.add_argument("--bucket", action="append", help="Filter to specific Supabase bucket(s).")
    parser.add_argument("--concurrency", type=int, default=8, help="Concurrent transfer workers (default: 8).")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of objects to transfer.")
    parser.add_argument("--force", action="store_true", help="Re-upload even if already present in state/GCS.")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
