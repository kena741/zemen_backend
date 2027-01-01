"""Migrate Supabase auth.users -> Staging public.users (role-scoped, preserves passwords).

Handles:
1. Preserving Supabase bcrypt password hashes (`auth.users.encrypted_password` -> `users.hashed_password`),
   with fallback to profile `password` (bcrypt-hashed if plaintext) if `encrypted_password` is missing.
2. Splitting multi-role `auth.users` into separate role-scoped `users` rows for
   `customer`, `provider`, `handyman`, and `admin`.
3. Backfilling missing email/phone from linked profile tables.
4. Deduplicating active Supabase users within `(lower(email), role)` and `(phone, role)`.
5. Resolving collisions against EXISTING Staging `users` rows without deleting them:
   when an incoming `(lower(email), role)` or `(phone, role)` already exists in Staging,
   the existing Staging `users.id` is preserved and the mapping is saved to
   `scripts/migration/state/user_id_remap.json` for all downstream scripts.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import asyncpg
import httpx

from app.core.auth.hashing import hash_password
from scripts.migration.common import (
    USER_REMAP_PATH,
    MigrationResult,
    UserRemap,
    clean_email,
    clean_phone,
    deterministic_role_user_id,
    get_table_columns,
    logger,
    make_base_parser,
    open_connections,
    print_summary,
    resolve_state_dir,
    save_user_remap,
    upsert_batch,
)

ROLE_PRIORITY: tuple[str, ...] = ("customer", "provider", "handyman", "admin")


async def _fetch_auth_users_via_db(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            id,
            email,
            phone,
            encrypted_password AS hashed_password,
            COALESCE(is_anonymous, false) AS is_anonymous,
            email_confirmed_at,
            phone_confirmed_at,
            last_sign_in_at,
            banned_until,
            deleted_at,
            created_at,
            updated_at
        FROM auth.users
        ORDER BY created_at ASC
        """
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["is_active"] = d["banned_until"] is None and d["deleted_at"] is None
        out.append(d)
    return out


def _fetch_auth_users_via_api(supabase_url: str, service_role_key: str) -> list[dict[str, Any]]:
    users: list[dict[str, Any]] = []
    page = 1
    per_page = 1000
    base = supabase_url.rstrip("/")
    headers = {"apikey": service_role_key, "Authorization": f"Bearer {service_role_key}"}

    with httpx.Client(timeout=30) as client:
        while True:
            resp = client.get(
                f"{base}/auth/v1/admin/users",
                params={"page": page, "per_page": per_page},
                headers=headers,
            )
            resp.raise_for_status()
            batch = resp.json().get("users", [])
            if not batch:
                break
            for u in batch:
                users.append(
                    {
                        "id": UUID(u["id"]),
                        "email": u.get("email") or None,
                        "phone": u.get("phone") or None,
                        "hashed_password": None,
                        "is_active": u.get("banned_until") is None,
                        "is_anonymous": bool(u.get("is_anonymous", False)),
                        "email_confirmed_at": u.get("email_confirmed_at"),
                        "phone_confirmed_at": u.get("phone_confirmed_at"),
                        "last_sign_in_at": u.get("last_sign_in_at"),
                        "banned_until": u.get("banned_until"),
                        "deleted_at": u.get("deleted_at"),
                        "created_at": u.get("created_at"),
                        "updated_at": u.get("updated_at") or u.get("created_at"),
                    }
                )
            if len(batch) < per_page:
                break
            page += 1
    return users


def _normalize_profile_password(raw_pw: Any) -> str | None:
    if not isinstance(raw_pw, str):
        return None
    pw = raw_pw.strip()
    if not pw:
        return None
    if pw.startswith(("$2a$", "$2b$", "$2y$")):
        return pw
    return hash_password(pw)


async def _fetch_role_profiles(
    src_conn: asyncpg.Connection,
) -> dict[str, dict[UUID, tuple[str | None, str | None, str | None]]]:
    """Return role -> {user_id: (email, phone, raw_profile_password)}."""
    role_maps: dict[str, dict[UUID, tuple[str | None, str | None, str | None]]] = {
        "customer": {},
        "provider": {},
        "handyman": {},
        "admin": {},
    }

    cust_rows = await src_conn.fetch(
        'SELECT user_id, email, phone, password FROM "public"."customer" '
        'WHERE user_id IS NOT NULL ORDER BY archived_at IS NOT NULL ASC, created_at DESC'
    )
    for r in cust_rows:
        uid = r["user_id"]
        if uid not in role_maps["customer"]:
            role_maps["customer"][uid] = (
                clean_email(r["email"]),
                clean_phone(r["phone"]),
                r["password"],
            )

    prov_rows = await src_conn.fetch(
        'SELECT user_id, email, "phoneNumber" AS phone, password FROM "public"."provider" '
        'WHERE user_id IS NOT NULL ORDER BY archived_at IS NOT NULL ASC, "createdAt" DESC'
    )
    for r in prov_rows:
        uid = r["user_id"]
        if uid not in role_maps["provider"]:
            role_maps["provider"][uid] = (
                clean_email(r["email"]),
                clean_phone(r["phone"]),
                r["password"],
            )

    hnd_rows = await src_conn.fetch(
        'SELECT user_id, email, "phoneNumber" AS phone, password FROM "public"."handyman" '
        'WHERE user_id IS NOT NULL ORDER BY "createdAt" DESC NULLS LAST'
    )
    for r in hnd_rows:
        uid = r["user_id"]
        if uid not in role_maps["handyman"]:
            role_maps["handyman"][uid] = (
                clean_email(r["email"]),
                clean_phone(r["phone"]),
                r["password"],
            )

    adm_rows = await src_conn.fetch(
        'SELECT user_id FROM "public"."admin" WHERE user_id IS NOT NULL'
    )
    for r in adm_rows:
        uid = r["user_id"]
        if uid not in role_maps["admin"]:
            role_maps["admin"][uid] = (None, None, None)

    return role_maps


async def _fetch_existing_staging_users(
    dst_conn: asyncpg.Connection | None,
) -> tuple[set[UUID], dict[tuple[str, str], UUID], dict[tuple[str, str], UUID]]:
    if dst_conn is None:
        return set(), {}, {}
    rows = await dst_conn.fetch(
        'SELECT id, role, lower(email) AS email, phone, deleted_at FROM "public"."users"'
    )
    existing_ids: set[UUID] = set()
    by_email_role: dict[tuple[str, str], UUID] = {}
    by_phone_role: dict[tuple[str, str], UUID] = {}
    for r in rows:
        uid = r["id"]
        existing_ids.add(uid)
        if r["deleted_at"] is None:
            if r["email"]:
                by_email_role[(r["email"], r["role"])] = uid
            if r["phone"]:
                by_phone_role[(r["phone"], r["role"])] = uid
    return existing_ids, by_email_role, by_phone_role


def _build_users_and_remap(
    raw_users: list[dict[str, Any]],
    role_profiles: dict[str, dict[UUID, tuple[str | None, str | None, str | None]]],
    stg_ids: set[UUID],
    stg_email_role: dict[tuple[str, str], UUID],
    stg_phone_role: dict[tuple[str, str], UUID],
    orphan_policy: str,
) -> tuple[list[dict[str, Any]], UserRemap, dict[str, int]]:
    stats = {
        "customer": 0,
        "provider": 0,
        "handyman": 0,
        "admin": 0,
        "split_multi_role": 0,
        "orphans_skipped": 0,
        "orphans_migrated": 0,
        "fallback_profile_pw": 0,
        "duplicates_merged": 0,
        "staging_collisions_mapped": 0,
    }
    remap = UserRemap()
    role_remap_attr = {
        "customer": remap.customer,
        "provider": remap.provider,
        "handyman": remap.handyman,
        "admin": remap.admin,
    }

    expanded: list[tuple[dict[str, Any], UUID]] = []
    for u in raw_users:
        uid: UUID = u["id"]
        base_email = clean_email(u.get("email"))
        base_phone = clean_phone(u.get("phone"))
        base_pw = u.get("hashed_password") or None

        matched_roles = [r for r in ROLE_PRIORITY if uid in role_profiles[r]]
        if not matched_roles:
            if orphan_policy == "skip":
                stats["orphans_skipped"] += 1
                continue
            stats["orphans_migrated"] += 1
            matched_roles = ["customer"]

        if len(matched_roles) > 1:
            stats["split_multi_role"] += 1

        for idx, role in enumerate(matched_roles):
            stats[role] += 1
            contact = role_profiles[role].get(uid)
            email = base_email or (contact[0] if contact else None)
            phone = base_phone or (contact[1] if contact else None)
            hashed_pw = base_pw
            if not hashed_pw and contact and contact[2]:
                normalized_pw = _normalize_profile_password(contact[2])
                if normalized_pw:
                    hashed_pw = normalized_pw
                    stats["fallback_profile_pw"] += 1

            target_id = uid if idx == 0 else deterministic_role_user_id(uid, role)
            if idx > 0:
                role_remap_attr[role][str(uid)] = str(target_id)

            row = dict(u)
            row["id"] = target_id
            row["role"] = role
            row["email"] = email
            row["phone"] = phone
            row["hashed_password"] = hashed_pw
            expanded.append((row, uid))

    epoch = datetime.min.replace(tzinfo=timezone.utc)
    expanded.sort(
        key=lambda item: (
            1 if item[0].get("is_active") else 0,
            1 if item[0].get("hashed_password") else 0,
            item[0].get("last_sign_in_at") or epoch,
            item[0].get("created_at") or epoch,
        ),
        reverse=True,
    )

    seen_email_role: dict[tuple[str, str], dict[str, Any]] = {}
    seen_phone_role: dict[tuple[str, str], dict[str, Any]] = {}
    to_insert: list[dict[str, Any]] = []

    for row, orig_supa_uid in expanded:
        role = row["role"]
        email = row.get("email")
        phone = row.get("phone")
        is_deleted = row.get("deleted_at") is not None
        role_map = role_remap_attr[role]

        if not is_deleted:
            stg_winner: UUID | None = None
            if row["id"] in stg_ids:
                stg_winner = row["id"]
            elif email and (email, role) in stg_email_role:
                stg_winner = stg_email_role[(email, role)]
            elif phone and (phone, role) in stg_phone_role:
                stg_winner = stg_phone_role[(phone, role)]

            if stg_winner is not None:
                stats["staging_collisions_mapped"] += 1
                role_map[str(orig_supa_uid)] = str(stg_winner)
                role_map[str(row["id"])] = str(stg_winner)
                continue

            supa_winner: dict[str, Any] | None = None
            if email and (email, role) in seen_email_role:
                supa_winner = seen_email_role[(email, role)]
            elif phone and (phone, role) in seen_phone_role:
                supa_winner = seen_phone_role[(phone, role)]

            if supa_winner is not None:
                stats["duplicates_merged"] += 1
                if not supa_winner.get("email") and email and (email, role) not in seen_email_role:
                    supa_winner["email"] = email
                    seen_email_role[(email, role)] = supa_winner
                if not supa_winner.get("phone") and phone and (phone, role) not in seen_phone_role:
                    supa_winner["phone"] = phone
                    seen_phone_role[(phone, role)] = supa_winner
                if not supa_winner.get("hashed_password") and row.get("hashed_password"):
                    supa_winner["hashed_password"] = row["hashed_password"]

                role_map[str(orig_supa_uid)] = str(supa_winner["id"])
                role_map[str(row["id"])] = str(supa_winner["id"])
                continue

            if email:
                seen_email_role[(email, role)] = row
            if phone:
                seen_phone_role[(phone, role)] = row

        to_insert.append(row)

    return to_insert, remap, stats


async def migrate(
    src_conn: asyncpg.Connection,
    dst_conn: asyncpg.Connection | None,
    env: dict[str, str],
    *,
    dry_run: bool,
    on_conflict: str,
    batch_size: int,
    orphan_policy: str = "skip",
    remap_path: Path = USER_REMAP_PATH,
) -> tuple[MigrationResult, UserRemap]:
    t0 = time.monotonic()
    try:
        raw_users = await _fetch_auth_users_via_db(src_conn)
    except asyncpg.InsufficientPrivilegeError:
        supa_url = env.get("SUPABASE_URL", "")
        service_key = env.get("SUPABASE_SERVICE_ROLE_KEY", "")
        if not supa_url or not service_key:
            raise RuntimeError(
                "Source DB lacks SELECT on auth.users and SUPABASE_SERVICE_ROLE_KEY is unset."
            )
        raw_users = _fetch_auth_users_via_api(supa_url, service_key)
        logger.warning(
            "[auth.users -> users] Fetched via Auth Admin API (auth.users password hashes unavailable)."
        )

    role_profiles = await _fetch_role_profiles(src_conn)
    stg_ids, stg_email_role, stg_phone_role = await _fetch_existing_staging_users(dst_conn)

    users, remap, stats = _build_users_and_remap(
        raw_users,
        role_profiles,
        stg_ids,
        stg_email_role,
        stg_phone_role,
        orphan_policy,
    )
    with_pw = sum(1 for u in users if u.get("hashed_password"))
    logger.info(
        "[auth.users -> users] raw=%d cust=%d prov=%d hnd=%d adm=%d split=%d "
        "orphans_skip=%d dedup=%d stg_collisions=%d fallback_pw=%d -> to_insert=%d (with_password=%d)",
        len(raw_users),
        stats["customer"],
        stats["provider"],
        stats["handyman"],
        stats["admin"],
        stats["split_multi_role"],
        stats["orphans_skipped"],
        stats["duplicates_merged"],
        stats["staging_collisions_mapped"],
        stats["fallback_profile_pw"],
        len(users),
        with_pw,
    )

    before_count = (
        int(await dst_conn.fetchval('SELECT count(*) FROM "public"."users"'))
        if dst_conn is not None
        else 0
    )

    if dry_run or dst_conn is None:
        return (
            MigrationResult(
                table="users (auth.users)",
                source_count=len(raw_users),
                prepared_count=len(users),
                skipped_count=stats["orphans_skipped"]
                + stats["duplicates_merged"]
                + stats["staging_collisions_mapped"],
                before_count=before_count,
                after_count=before_count,
                elapsed_s=time.monotonic() - t0,
            ),
            remap,
        )

    dst_cols = await get_table_columns(dst_conn, "users")
    cols = [
        "id",
        "role",
        "email",
        "phone",
        "hashed_password",
        "is_active",
        "is_anonymous",
        "email_confirmed_at",
        "phone_confirmed_at",
        "last_sign_in_at",
        "banned_until",
        "deleted_at",
        "created_at",
        "updated_at",
    ]
    async with dst_conn.transaction():
        await upsert_batch(
            dst_conn,
            "users",
            cols,
            ["id"],
            dst_cols,
            users,
            on_conflict=on_conflict,
            batch_size=batch_size,
            any_unique_conflict=True,
        )
    save_user_remap(remap, remap_path)
    logger.info(
        "[users] Saved user_id remap state to %s (cust=%d, prov=%d, hnd=%d, adm=%d).",
        remap_path,
        len(remap.customer),
        len(remap.provider),
        len(remap.handyman),
        len(remap.admin),
    )

    after_count = int(await dst_conn.fetchval('SELECT count(*) FROM "public"."users"'))
    return (
        MigrationResult(
            table="users (auth.users)",
            source_count=len(raw_users),
            prepared_count=len(users),
            skipped_count=stats["orphans_skipped"]
            + stats["duplicates_merged"]
            + stats["staging_collisions_mapped"],
            before_count=before_count,
            after_count=after_count,
            elapsed_s=time.monotonic() - t0,
        ),
        remap,
    )


async def run(args) -> int:
    state_dir = resolve_state_dir(getattr(args, "target_env", "staging"), getattr(args, "state_dir", None))
    remap_path = state_dir / "user_id_remap.json"
    async with open_connections(args) as (src_conn, dst_conn, env):
        res, _ = await migrate(
            src_conn,
            dst_conn,
            env,
            dry_run=args.dry_run,
            on_conflict=args.on_conflict,
            batch_size=args.batch_size,
            orphan_policy=args.orphan_auth_policy,
            remap_path=remap_path,
        )
    print_summary([res], args.dry_run)
    return 0


def main() -> int:
    parser = make_base_parser("Migrate Supabase auth.users -> Staging public.users.")
    parser.add_argument(
        "--orphan-auth-policy",
        choices=("skip", "customer"),
        default="skip",
        help="How to handle auth.users without any linked profile (default: skip).",
    )
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
