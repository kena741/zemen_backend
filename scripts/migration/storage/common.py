"""Shared helpers, bucket mappings, and GCS auth for storage migration."""

from __future__ import annotations

import logging
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

import asyncpg
from google.auth.credentials import Credentials as GoogleCredentials
from google.auth.exceptions import DefaultCredentialsError
from google.cloud import storage

from app.config import settings
from app.core.storage.gcs import get_gcs_client
from scripts.migration.common import (
    STATE_DIR,
    load_env_defaults,
    mask_pg_url,
    normalize_pg_url,
    resolve_state_dir,
    resolve_target_url,
    setup_logging,
)

logger = setup_logging("storage_migration")

STORAGE_STATE_DIR = STATE_DIR
MANIFEST_PATH = STORAGE_STATE_DIR / "storage_manifest.json"
TRANSFER_STATE_PATH = STORAGE_STATE_DIR / "storage_transfer_state.json"
URL_MAP_PATH = STORAGE_STATE_DIR / "storage_url_map.json"
MISSING_OBJECTS_PATH = STORAGE_STATE_DIR / "missing_supabase_objects.json"
REWRITE_LOG_PATH = STORAGE_STATE_DIR / "db_url_rewrite_log.jsonl"


@dataclass(frozen=True)
class StorageStatePaths:
    state_dir: Path
    manifest: Path
    transfer_state: Path
    url_map: Path
    missing_objects: Path
    rewrite_log: Path


def get_storage_state_paths(
    target_env: str = "staging",
    state_dir_arg: str | None = None,
) -> StorageStatePaths:
    d = resolve_state_dir(target_env, state_dir_arg)
    return StorageStatePaths(
        state_dir=d,
        manifest=d / "storage_manifest.json",
        transfer_state=d / "storage_transfer_state.json",
        url_map=d / "storage_url_map.json",
        missing_objects=d / "missing_supabase_objects.json",
        rewrite_log=d / "db_url_rewrite_log.jsonl",
    )

# Supabase Storage URL pattern (public, authenticated, or signed object URLs)
SUPABASE_OBJECT_URL_RE = re.compile(
    r"https://[a-zA-Z0-9.-]*supabase\.co/storage/v1/object/(?:public|authenticated|sign)/([^/]+)/([^?\s\"'<>\\|]+)(?:\?[^\s\"'<>\\|]*)?"
)

# Supabase bucket -> (GCS bucket, destination prefix inside GCS bucket)
# Note: Only zemen_services is accessible by the active Staging GCS account;
# betegnabucket objects preserve their original top-level folder structure at
# zemen_services/<object_path>, while feedback and public-assets keep their
# bucket prefix inside zemen_services to avoid collisions.
DEFAULT_BUCKET_MAPPING: dict[str, tuple[str, str]] = {
    "betegnabucket": ("zemen_services", ""),
    "feedback": ("zemen_services", "feedback/"),
    "public-assets": ("zemen_services", "public-assets/"),
    "admin-documents": ("zemen_services", "admin-documents/"),
}


@dataclass(frozen=True)
class ColumnTarget:
    table: str
    column: str
    col_type: str  # "text" | "text[]" | "jsonb"


# Target Staging columns to rewrite (17 columns across 11 tables).
# Intentionally excludes admin_activity_log.metadata (historical audit logs)
# and never alters firebasestorage.googleapis.com URLs.
TARGET_COLUMNS: tuple[ColumnTarget, ...] = (
    ColumnTarget("banner", "image", "text"),
    ColumnTarget("blog_post", "cover_image", "text"),
    ColumnTarget("booked_service", "service_image", "text"),
    ColumnTarget("booked_service", "service_details", "jsonb"),
    ColumnTarget("booked_service", "service_proof", "jsonb"),
    ColumnTarget("category", "image", "text"),
    ColumnTarget("companies", "banner_image", "text"),
    ColumnTarget("customer", "profile_image", "text"),
    ColumnTarget("customer", "profile_pic", "text"),
    ColumnTarget("customer_service_details", "service_images", "text[]"),
    ColumnTarget("customer_service_details", "category_image", "text"),
    ColumnTarget("handyman", "profileImage", "text"),
    ColumnTarget("provider", "profile_image", "text"),
    ColumnTarget("provider", "profileImage", "text"),
    ColumnTarget("provider", "company_license_url", "text"),
    ColumnTarget("service", "service_image", "jsonb"),
    ColumnTarget("verify_documents", "documentImage", "text"),
)

# Columns intentionally left untouched during Staging DB rewrite.
EXCLUDED_AUDIT_COLUMNS: set[tuple[str, str]] = {
    ("admin_activity_log", "metadata"),
}


class GcloudAccessTokenCredentials(GoogleCredentials):
    """Short-lived bearer credentials backed by `gcloud auth print-access-token`.

    Used automatically when local `.env` lacks `GCS_CREDENTIALS_JSON` /
    `GCS_CREDENTIALS_FILE` and ADC is not configured, while `gcloud` CLI is
    already authenticated with bucket access.
    """

    def __init__(self, refresh_interval_seconds: int = 2400) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._refresh_interval_seconds = refresh_interval_seconds
        self._last_refresh = 0.0
        self.refresh(None)

    def refresh(self, request: Any) -> None:
        with self._lock:
            now = time.monotonic()
            if self.token and (now - self._last_refresh) < 60:
                return
            token = subprocess.check_output(
                ["gcloud", "auth", "print-access-token", "--quiet"],
                text=True,
                timeout=15,
            ).strip()
            if not token:
                raise RuntimeError("Empty access token returned by gcloud auth print-access-token")
            self.token = token
            self.expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
                seconds=self._refresh_interval_seconds
            )
            self._last_refresh = now


def build_gcs_client(project_id: str | None = None) -> tuple[storage.Client, str]:
    """Build a GCS client using app.core.storage.gcs first, with gcloud fallback."""
    target_project = project_id or settings.GCS_PROJECT_ID
    try:
        client = get_gcs_client()
        return client, "app.core.storage.gcs.get_gcs_client"
    except DefaultCredentialsError:
        logger.info(
            "Default ADC / JSON key not set locally; falling back to active gcloud auth token."
        )
        creds = GcloudAccessTokenCredentials()
        client = storage.Client(project=target_project, credentials=creds)
        return client, "gcloud auth print-access-token"


def map_supabase_object_to_gcs(
    supa_bucket: str,
    supa_path: str,
    bucket_mapping: dict[str, tuple[str, str]] | None = None,
) -> tuple[str, str]:
    """Return (gcs_bucket, gcs_object_path) preserving original folder structure."""
    mapping = bucket_mapping or DEFAULT_BUCKET_MAPPING
    gcs_bucket, prefix = mapping.get(supa_bucket, (settings.GCS_DEFAULT_BUCKET, f"{supa_bucket}/"))
    clean_path = supa_path.lstrip("/")
    if prefix:
        dest_path = f"{prefix.rstrip('/')}/{clean_path}"
    else:
        dest_path = clean_path
    return gcs_bucket, dest_path


def build_gcs_public_url(
    gcs_bucket: str,
    gcs_object_path: str,
    public_base: str | None = None,
) -> str:
    """Construct properly URL-encoded GCS public HTTPS URL."""
    base = (public_base or settings.GCS_PUBLIC_URL_BASE).rstrip("/")
    encoded_path = quote(gcs_object_path.lstrip("/"), safe="/")
    return f"{base}/{gcs_bucket}/{encoded_path}"


def parse_supabase_storage_url(url: str) -> tuple[str, str] | None:
    """Extract (supabase_bucket, unquoted_object_path) from a Supabase Storage URL."""
    m = SUPABASE_OBJECT_URL_RE.fullmatch(url.strip())
    if not m:
        return None
    return m.group(1), unquote(m.group(2))


def extract_supabase_storage_urls(text: str) -> list[str]:
    """Find all full Supabase Storage object URLs inside arbitrary text."""
    return [m.group(0) for m in SUPABASE_OBJECT_URL_RE.finditer(text)]


async def open_readonly_supabase(source_url: str) -> asyncpg.Connection:
    """Connect to Supabase Postgres with session-level READ ONLY enforcement."""
    logger.info("Connecting to Supabase Postgres (READ ONLY): %s", mask_pg_url(source_url))
    conn = await asyncpg.connect(
        normalize_pg_url(source_url),
        statement_cache_size=0,
        timeout=30,
        command_timeout=120,
    )
    # Enforce read-only session at the Postgres level so no script can ever write to Supabase
    await conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    return conn


async def open_staging_db(target_url: str) -> asyncpg.Connection:
    """Connect to target backend Postgres."""
    logger.info("Connecting to target Postgres: %s", mask_pg_url(target_url))
    return await asyncpg.connect(
        normalize_pg_url(target_url),
        statement_cache_size=0,
        timeout=30,
        command_timeout=120,
    )


def resolve_db_urls(
    source_arg: str | None = None,
    target_arg: str | None = None,
    target_env: str = "staging",
) -> tuple[str, str, dict[str, str]]:
    """Resolve SUPABASE_DATABASE_URL and target DB URL from args/env."""
    env = load_env_defaults()
    source_url = source_arg or env.get("SUPABASE_DATABASE_URL")
    target_url = resolve_target_url(env, target_arg, target_env)
    if not source_url:
        raise RuntimeError("Missing SUPABASE_DATABASE_URL.")
    if not target_url:
        env_key = "PRODUCTION_DATABASE_URL" if target_env == "production" else "STAGING_DATABASE_URL"
        raise RuntimeError(f"Missing {env_key}.")
    return source_url, target_url, env
