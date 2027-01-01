# Supabase Storage → GCS Migration Scripts

These scripts copy media objects from Supabase Storage to Google Cloud Storage (`zemen_services`) and rewrite Staging DB URLs without modifying Supabase.

## Rules Enforced by Code

- **Supabase is strictly READ-ONLY**: `open_readonly_supabase()` executes `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY`, and Supabase Storage is only accessed with HTTP `GET`.
- **Historical audit data untouched**: `admin_activity_log.metadata` is excluded from `TARGET_COLUMNS`.
- **Firebase URLs untouched**: `firebasestorage.googleapis.com` URLs are left intact.
- **Dangling URLs untouched & reported**: Any Staging URL pointing to an object that does not exist in Supabase `storage.objects` is logged to `scripts/migration/state/missing_supabase_objects.json` and left as-is in Staging.
- **Folder structure preserved**:
  - `betegnabucket/<path>` → `gs://zemen_services/<path>`
  - `feedback/<path>` → `gs://zemen_services/feedback/<path>`
  - `public-assets/<path>` → `gs://zemen_services/public-assets/<path>`
- **GCS Auth**: Uses `app.core.storage.gcs.get_gcs_client()` (`GCS_CREDENTIALS_JSON`, `GCS_CREDENTIALS_FILE`, or ADC) first, and falls back to `gcloud auth print-access-token` automatically when running locally without a service account JSON key.

## Scripts

1. `migrate_objects.py` — Exports manifest (`storage_manifest.json`), logs missing Supabase objects (`missing_supabase_objects.json`), downloads all 2,274 Supabase objects, uploads them to `zemen_services`, and records `storage_url_map.json` + `storage_transfer_state.json`.
2. `rewrite_db_urls.py` — Rewrites confirmed migrated URLs across the 17 Staging columns in 11 tables (`text`, `text[]`, `jsonb`) and logs reversible per-row changes to `db_url_rewrite_log.jsonl`.
3. `verify_storage.py` — Scans all Staging `public` columns for remaining `supabase.co` URLs and runs HTTP `HEAD` checks on migrated GCS URLs.

## Execution Order (Run Only After Review)

```bash
# 1. Dry-run manifest & GCS read check (no uploads)
.venv/bin/python -m scripts.migration.storage.migrate_objects --dry-run

# 2. Migrate all objects from Supabase Storage -> GCS
.venv/bin/python -m scripts.migration.storage.migrate_objects

# 3. Dry-run Staging DB URL rewrite (no DB writes)
.venv/bin/python -m scripts.migration.storage.rewrite_db_urls --dry-run

# 4. Rewrite URLs in Staging DB
.venv/bin/python -m scripts.migration.storage.rewrite_db_urls

# 5. Verify DB & GCS HTTP 200 reachability
.venv/bin/python -m scripts.migration.storage.verify_storage
```
