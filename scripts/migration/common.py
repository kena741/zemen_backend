"""Shared helpers for non-destructive Supabase -> Staging data migration."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, AsyncIterator
from urllib.parse import quote
from uuid import NAMESPACE_URL, UUID, uuid5

import asyncpg
from dotenv import dotenv_values

from app.core.utils.phone import normalize_ethiopian_phone

REPO_ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = Path(__file__).resolve().parent / "state"
USER_REMAP_PATH = STATE_DIR / "user_id_remap.json"

_NUM_RE = re.compile(r"^-?[0-9]+(\.[0-9]+)?$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def setup_logging(name: str = "migration") -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    return logging.getLogger(name)


logger = setup_logging()


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str
    udt_name: str
    is_nullable: bool


@dataclass
class UserRemap:
    """Role-scoped Supabase auth.users.id -> Staging users.id mappings."""

    customer: dict[str, str] = field(default_factory=dict)
    provider: dict[str, str] = field(default_factory=dict)
    handyman: dict[str, str] = field(default_factory=dict)
    admin: dict[str, str] = field(default_factory=dict)

    def _resolve(self, mapping: dict[str, str], uid: Any) -> UUID | None:
        parsed = parse_uuid(uid)
        if parsed is None:
            return None
        mapped = mapping.get(str(parsed))
        return UUID(mapped) if mapped else parsed

    def resolve_customer(self, uid: Any) -> UUID | None:
        return self._resolve(self.customer, uid)

    def resolve_provider(self, uid: Any) -> UUID | None:
        return self._resolve(self.provider, uid)

    def resolve_handyman(self, uid: Any) -> UUID | None:
        return self._resolve(self.handyman, uid)

    def resolve_admin(self, uid: Any) -> UUID | None:
        return self._resolve(self.admin, uid)

    def resolve_any(self, uid: Any) -> UUID | None:
        """Resolve an ambiguous user_id across role maps."""
        parsed = parse_uuid(uid)
        if parsed is None:
            return None
        key = str(parsed)
        for mapping in (self.customer, self.provider, self.handyman, self.admin):
            if key in mapping:
                return UUID(mapping[key])
        return parsed


def load_user_remap(path: Path = USER_REMAP_PATH) -> UserRemap:
    if not path.exists():
        return UserRemap()
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return UserRemap(
        customer=dict(data.get("customer", {})),
        provider=dict(data.get("provider", {})),
        handyman=dict(data.get("handyman", {})),
        admin=dict(data.get("admin", {})),
    )


def save_user_remap(remap: UserRemap, path: Path = USER_REMAP_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "customer": remap.customer,
                "provider": remap.provider,
                "handyman": remap.handyman,
                "admin": remap.admin,
            },
            f,
            indent=2,
            sort_keys=True,
        )


def load_env_defaults() -> dict[str, str]:
    """Merge inventory/.env and .env without overriding explicit environment vars."""
    merged: dict[str, str] = {}
    for rel in ("inventory/.env", ".env"):
        path = REPO_ROOT / rel
        if path.exists():
            for k, v in dotenv_values(path).items():
                if v is not None and v != "":
                    merged[k] = v
    for k, v in os.environ.items():
        if v != "":
            merged[k] = v
    return merged


def normalize_pg_url(url: str) -> str:
    clean = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    if "://" not in clean or "@" not in clean:
        return clean
    scheme, rest = clean.split("://", 1)
    userinfo, hostpart = rest.rsplit("@", 1)
    if ":" not in userinfo:
        return clean
    user, password = userinfo.split(":", 1)
    if any(ch in password for ch in ("?", "#", "/", "@", "&", "=", " ")):
        password = quote(password, safe="")
    return f"{scheme}://{user}:{password}@{hostpart}"


def mask_pg_url(url: str) -> str:
    clean = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    return clean.rsplit("@", 1)[-1] if "@" in clean else clean


def resolve_state_dir(target_env: str = "staging", state_dir_arg: str | None = None) -> Path:
    """Return isolated state directory per target environment."""
    if state_dir_arg:
        return Path(state_dir_arg)
    if target_env == "production":
        return STATE_DIR / "production"
    return STATE_DIR


def resolve_target_url(
    env: dict[str, str],
    target_arg: str | None = None,
    target_env: str = "staging",
) -> str | None:
    if target_arg:
        return target_arg
    if target_env == "production":
        return env.get("PRODUCTION_DATABASE_URL")
    return env.get("STAGING_DATABASE_URL")


def make_base_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--source",
        help="Source Supabase Postgres URL (defaults to SUPABASE_DATABASE_URL).",
    )
    parser.add_argument(
        "--target",
        help="Target Postgres URL (overrides --target-env).",
    )
    parser.add_argument(
        "--target-env",
        choices=("staging", "production"),
        default="staging",
        help="Target backend environment (default: staging).",
    )
    parser.add_argument(
        "--state-dir",
        help="State directory for user_id_remap.json (defaults to state/ or state/production/).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read and transform data without writing to target.",
    )
    parser.add_argument(
        "--on-conflict",
        choices=("nothing", "update"),
        default="nothing",
        help="Conflict handling strategy (default: nothing — preserves target data).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Batch size for inserts (default: 500).",
    )
    return parser


@asynccontextmanager
async def open_connections(
    args: argparse.Namespace,
) -> AsyncIterator[tuple[asyncpg.Connection, asyncpg.Connection | None, dict[str, str]]]:
    env = load_env_defaults()
    target_env = getattr(args, "target_env", "staging")
    source_url = getattr(args, "source", None) or env.get("SUPABASE_DATABASE_URL")
    target_url = resolve_target_url(env, getattr(args, "target", None), target_env)

    if not source_url:
        raise RuntimeError("Missing source URL. Set SUPABASE_DATABASE_URL or pass --source.")
    if not getattr(args, "dry_run", False) and not target_url:
        env_key = "PRODUCTION_DATABASE_URL" if target_env == "production" else "STAGING_DATABASE_URL"
        raise RuntimeError(f"Missing target URL. Set {env_key} or pass --target.")

    logger.info("Connecting to source (READ ONLY): %s", mask_pg_url(source_url))
    src_conn = await asyncpg.connect(
        normalize_pg_url(source_url),
        statement_cache_size=0,
        timeout=30,
        command_timeout=120,
    )
    await src_conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    dst_conn: asyncpg.Connection | None = None
    if target_url:
        logger.info("Connecting to target (%s): %s", target_env, mask_pg_url(target_url))
        dst_conn = await asyncpg.connect(
            normalize_pg_url(target_url),
            statement_cache_size=0,
            timeout=30,
            command_timeout=120,
        )

    try:
        yield src_conn, dst_conn, env
    finally:
        if not src_conn.is_closed():
            await src_conn.close()
        if dst_conn is not None and not dst_conn.is_closed():
            await dst_conn.close()


async def get_table_columns(
    conn: asyncpg.Connection, table: str, schema: str = "public"
) -> dict[str, ColumnInfo]:
    rows = await conn.fetch(
        """
        SELECT column_name, data_type, udt_name, is_nullable
        FROM information_schema.columns
        WHERE table_schema = $1 AND table_name = $2
        ORDER BY ordinal_position
        """,
        schema,
        table,
    )
    return {
        r["column_name"]: ColumnInfo(
            name=r["column_name"],
            data_type=r["data_type"],
            udt_name=r["udt_name"],
            is_nullable=(r["is_nullable"] == "YES"),
        )
        for r in rows
    }


async def get_primary_key_columns(
    conn: asyncpg.Connection, table: str, schema: str = "public"
) -> list[str]:
    rows = await conn.fetch(
        """
        SELECT kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        WHERE tc.table_schema = $1
          AND tc.table_name = $2
          AND tc.constraint_type = 'PRIMARY KEY'
        ORDER BY kcu.ordinal_position
        """,
        schema,
        table,
    )
    return [r["column_name"] for r in rows]


async def get_existing_ids(
    conn: asyncpg.Connection, table: str, col: str = "id"
) -> set[Any]:
    rows = await conn.fetch(f'SELECT "{col}" FROM "public"."{table}"')
    return {r[0] for r in rows}


def clean_email(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = val.strip().lower()
    return cleaned or None


def clean_phone(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    raw = val.strip()
    if not raw:
        return None
    return normalize_ethiopian_phone(raw)


def parse_uuid(val: Any) -> UUID | None:
    if val is None:
        return None
    if isinstance(val, UUID):
        return val
    s = str(val).strip()
    if not s or not _UUID_RE.match(s):
        return None
    return UUID(s)


def parse_numeric(val: Any, default: Decimal | None = None) -> Decimal | None:
    if val is None:
        return default
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    s = str(val).strip()
    if not s or not _NUM_RE.match(s):
        return default
    try:
        return Decimal(s)
    except InvalidOperation:
        return default


def to_json_str(val: Any) -> Any:
    if val is None or isinstance(val, str):
        return val
    return json.dumps(val)


def deterministic_role_user_id(old_user_id: UUID, role: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"zemen:{role}:{old_user_id}")


def deterministic_provider_user_id(old_user_id: UUID) -> UUID:
    return deterministic_role_user_id(old_user_id, "provider")


def adapt_value(val: Any, col: ColumnInfo | None) -> Any:
    if val is None or col is None:
        return val
    udt = col.udt_name
    if udt == "jsonb":
        return to_json_str(val)
    if udt == "_jsonb" and isinstance(val, list):
        return [to_json_str(item) for item in val]
    if udt == "numeric":
        return parse_numeric(val)
    if udt in ("int2", "int4", "int8"):
        if isinstance(val, bool):
            return int(val)
        if isinstance(val, float):
            return int(val)
        if isinstance(val, Decimal):
            return int(val)
        if isinstance(val, str):
            s = val.strip()
            return int(float(s)) if s else None
    if udt == "uuid":
        return parse_uuid(val)
    if udt == "_uuid" and isinstance(val, list):
        return [u for u in (parse_uuid(item) for item in val) if u is not None]
    if udt == "text":
        return val if isinstance(val, str) else str(val)
    if udt == "timestamptz" and isinstance(val, datetime) and val.tzinfo is None:
        return val.replace(tzinfo=timezone.utc)
    if udt == "timestamp" and isinstance(val, datetime) and val.tzinfo is not None:
        return val.astimezone(timezone.utc).replace(tzinfo=None)
    return val


async def upsert_batch(
    target_conn: asyncpg.Connection,
    table: str,
    columns: list[str],
    pk_columns: list[str],
    col_info: dict[str, ColumnInfo],
    rows: list[dict[str, Any]],
    on_conflict: str = "nothing",
    batch_size: int = 500,
    *,
    any_unique_conflict: bool = False,
) -> int:
    if not rows:
        return 0

    quoted_cols = ", ".join(f'"{c}"' for c in columns)
    placeholders = ", ".join(
        f"${i + 1}::{col_info[c].udt_name}"
        if c in col_info and col_info[c].udt_name in ("jsonb", "_jsonb")
        else f"${i + 1}"
        for i, c in enumerate(columns)
    )

    if on_conflict == "nothing" and any_unique_conflict:
        conflict_sql = "ON CONFLICT DO NOTHING"
    elif pk_columns and all(pk in columns for pk in pk_columns):
        pk_target = ", ".join(f'"{c}"' for c in pk_columns)
        if on_conflict == "update":
            pk_set = set(pk_columns)
            non_pk = [c for c in columns if c not in pk_set]
            if non_pk:
                updates = ", ".join(f'"{c}" = EXCLUDED."{c}"' for c in non_pk)
                conflict_sql = f"ON CONFLICT ({pk_target}) DO UPDATE SET {updates}"
            else:
                conflict_sql = f"ON CONFLICT ({pk_target}) DO NOTHING"
        else:
            conflict_sql = f"ON CONFLICT ({pk_target}) DO NOTHING"
    else:
        conflict_sql = ""

    sql = f'INSERT INTO "public"."{table}" ({quoted_cols}) VALUES ({placeholders}) {conflict_sql}'.strip()

    total = 0
    total_batches = (len(rows) + batch_size - 1) // batch_size
    for batch_idx, start in enumerate(range(0, len(rows), batch_size), start=1):
        chunk = rows[start : start + batch_size]
        records = [
            tuple(adapt_value(row.get(c), col_info.get(c)) for c in columns)
            for row in chunk
        ]
        try:
            await target_conn.executemany(sql, records)
        except Exception as exc:
            logger.error(
                "[%s] Batch %d/%d (rows %d..%d) failed: %s: %s",
                table,
                batch_idx,
                total_batches,
                start + 1,
                start + len(chunk),
                type(exc).__name__,
                exc,
            )
            raise
        total += len(chunk)
    return total


@dataclass
class MigrationResult:
    table: str
    source_count: int
    prepared_count: int
    skipped_count: int
    before_count: int
    after_count: int
    elapsed_s: float
    status: str = "ok"


def print_summary(results: list[MigrationResult], dry_run: bool) -> None:
    print("\n=== Migration Summary ===")
    print(
        f"{'Table':<34} {'Source':>7} {'Ready':>7} {'Skip':>6} "
        f"{'Before':>7} {'Insert':>7} {'After':>7} {'Time(s)':>8} {'Status':>7}"
    )
    print("-" * 102)
    for r in results:
        if dry_run:
            print(
                f"{r.table:<34} {r.source_count:>7} {r.prepared_count:>7} {r.skipped_count:>6} "
                f"{r.before_count:>7} {'-':>7} {'-':>7} {r.elapsed_s:>8.2f} {r.status:>7}"
            )
        else:
            ins = r.after_count - r.before_count
            print(
                f"{r.table:<34} {r.source_count:>7} {r.prepared_count:>7} {r.skipped_count:>6} "
                f"{r.before_count:>7} {ins:>7} {r.after_count:>7} {r.elapsed_s:>8.2f} {r.status:>7}"
            )
    print("-" * 102)


async def fetch_all_paginated(
    conn: asyncpg.Connection,
    table: str,
    schema: str = "public",
    page_size: int = 500,
) -> list[dict[str, Any]]:
    """Fetch all rows from a table, using keyset pagination on `id` for larger tables."""
    total = int(await conn.fetchval(f'SELECT count(*) FROM "{schema}"."{table}"'))
    if total == 0:
        return []
    if total <= page_size:
        records = await conn.fetch(f'SELECT * FROM "{schema}"."{table}"')
        return [dict(r) for r in records]

    cols = await get_table_columns(conn, table, schema=schema)
    if "id" not in cols:
        records = await conn.fetch(f'SELECT * FROM "{schema}"."{table}"')
        return [dict(r) for r in records]

    rows: list[dict[str, Any]] = []
    last_id: Any = None
    while True:
        if last_id is None:
            chunk = await conn.fetch(
                f'SELECT * FROM "{schema}"."{table}" ORDER BY "id" ASC LIMIT $1',
                page_size,
            )
        else:
            chunk = await conn.fetch(
                f'SELECT * FROM "{schema}"."{table}" WHERE "id" > $1 ORDER BY "id" ASC LIMIT $2',
                last_id,
                page_size,
            )
        if not chunk:
            break
        for r in chunk:
            rows.append(dict(r))
        last_id = chunk[-1]["id"]
        if len(rows) % (page_size * 4) == 0 or len(rows) >= total:
            logger.info("  [%s] fetched %d/%d rows...", table, len(rows), total)
        if len(chunk) < page_size:
            break
    return rows


async def migrate_simple_table(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    table: str,
    *,
    dry_run: bool,
    on_conflict: str,
    batch_size: int,
    ignored_cols: set[str] | None = None,
    any_unique_conflict: bool = False,
    row_transform: Any = None,
) -> MigrationResult:
    """Generic helper for tables with compatible column names and optional row transform."""
    t0 = time.monotonic()
    rows = await fetch_all_paginated(src_conn, table, page_size=batch_size)
    src_count = len(rows)

    skipped = 0
    if row_transform is not None:
        transformed: list[dict[str, Any]] = []
        for r in rows:
            res = row_transform(r)
            if res is None:
                skipped += 1
            else:
                transformed.append(res)
        rows = transformed

    before_count = (
        int(await dst_conn.fetchval(f'SELECT count(*) FROM "public"."{table}"'))
        if dst_conn is not None
        else 0
    )

    if dry_run or dst_conn is None:
        return MigrationResult(
            table=table,
            source_count=src_count,
            prepared_count=len(rows),
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    if not rows:
        return MigrationResult(
            table=table,
            source_count=src_count,
            prepared_count=0,
            skipped_count=skipped,
            before_count=before_count,
            after_count=before_count,
            elapsed_s=time.monotonic() - t0,
        )

    dst_cols = await get_table_columns(dst_conn, table)
    pk_cols = await get_primary_key_columns(dst_conn, table)
    ignore = ignored_cols or set()
    cols = [c for c in rows[0].keys() if c not in ignore and c in dst_cols]

    async with dst_conn.transaction():
        await upsert_batch(
            dst_conn,
            table,
            cols,
            pk_cols,
            dst_cols,
            rows,
            on_conflict=on_conflict,
            batch_size=batch_size,
            any_unique_conflict=any_unique_conflict,
        )

    after_count = int(await dst_conn.fetchval(f'SELECT count(*) FROM "public"."{table}"'))
    return MigrationResult(
        table=table,
        source_count=src_count,
        prepared_count=len(rows),
        skipped_count=skipped,
        before_count=before_count,
        after_count=after_count,
        elapsed_s=time.monotonic() - t0,
    )
