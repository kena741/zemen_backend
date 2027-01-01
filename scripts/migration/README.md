# Supabase → Staging Non-Destructive Migration Scripts

These scripts merge Supabase data into Staging **without deleting existing Staging data** (`ON CONFLICT ... DO NOTHING` by default).

## Layout

- `common.py` — Shared Postgres connection helpers, type adapters, batch upserts, and `user_id_remap.json` persistence.
- `migrate_identical_tables.py` — Single script for the **17** tables with no structural schema differences (`admin_role`, `admin`, `admin_activity_log`, `languages`, `currencies`, `country_tax`, `app_settings`, `mobile_app_config`, `coupon`, `handyman`, `blog_post`, `blog_comment`, `blog_like`, `marketing_tracker_sheet`, `marketing_tracker_column`, `marketing_tracker_row`, `activities`).
- `tables/migrate_*.py` — Dedicated per-table scripts for the **24** non-empty differing tables (including `users`, `service` + `service_likes`, and `chat` + `chat_inbox` → normalized chat tables).
- `run_all.py` — Runs everything in FK-dependency order.
- `verify_migration.py` — Read-only row count & FK integrity verification.

> **Skipped intentionally**:
> - `subscriptions` (Staging holds 3 active plan definitions; Supabase has 0 rows with legacy Stripe schema)
> - `customer_referral_source` (skipped for now)
> - Empty differing tables (`admin_documents`, `bank_details`, `booking_document`, `document_deliveries`, `feedback`, `notifications`, `opportunities`, `opportunity_stage_history`, `page_views`, `provider_analytics`, `provider_availability_weekly`, `provider_blocked_dates`, `provider_customer`, `telebir_devices`)

## Usage

Run from the repository root using `.venv/bin/python -m ...`:

```bash
# 1. Full dry-run (no writes to Staging)
.venv/bin/python -m scripts.migration.run_all --dry-run

# 2. Full non-destructive migration
.venv/bin/python -m scripts.migration.run_all

# 3. Verify counts and FK integrity
.venv/bin/python -m scripts.migration.verify_migration
```

### Running Individual Scripts

Always run `migrate_users` before downstream user-linked scripts (`customer`, `provider`, `service`, `notification`, `chat`, `wallet_transaction`, `service_tier_payment`) so `scripts/migration/state/user_id_remap.json` is populated:

```bash
.venv/bin/python -m scripts.migration.tables.migrate_users --dry-run
.venv/bin/python -m scripts.migration.migrate_identical_tables --dry-run
.venv/bin/python -m scripts.migration.tables.migrate_service --dry-run
```
