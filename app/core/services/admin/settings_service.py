"""Core service for Admin Platform Configuration and Settings."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.config_service import _is_secret_key, redact_secrets
from app.domain.settings import (
    AppSettingDomain,
    CouponDomain,
    LanguageDomain,
    MobileAppConfigDomain,
    NavActionCountsDomain,
)
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.coupon_repo import CouponRepository
from app.persistence.repositories.language_repo import LanguageRepository
from app.persistence.repositories.mobile_app_config_repo import MobileAppConfigRepository
from app.persistence.repositories.nav_action_counts_repo import NavActionCountsRepository


# Mapping between frontend camelCase payload keys and DB section ids
SECTION_KEYS: dict[str, list[str]] = {
    "appSettings": ["settings", "appSettings"],
    "generalSettings": ["general", "generalSettings"],
    "policySettings": ["policy", "policySettings"],
    "paymentSettings": ["payment", "paymentSettings"],
    "contactUs": ["contact_us", "contactUs"],
    "adminCommission": ["admin_commission", "adminCommission"],
    "commissionTiers": ["commission_tiers", "commissionTiers"],
    "statusOptions": ["status", "statusOptions"],
    "constants": ["constant", "constants"],
}

# (response_dict_key, SECTION_KEYS_entry, default_value)
_SECTION_DEFS: tuple[tuple[str, str, Any], ...] = (
    ("app_settings", "appSettings", {}),
    ("general_settings", "generalSettings", {}),
    ("policy_settings", "policySettings", {}),
    ("payment_settings", "paymentSettings", {}),
    ("contact_us", "contactUs", {}),
    ("admin_commission", "adminCommission", {}),
    ("commission_tiers", "commissionTiers", {}),
    ("status_options", "statusOptions", []),
    ("constants", "constants", {}),
)

_LANGUAGE_ALIASES = frozenset({"languages", "language_settings", "languageSettings"})

_SECTION_BY_RESP_KEY: dict[str, tuple[str, Any]] = {
    resp_key: (SECTION_KEYS[section_key][0], default)
    for resp_key, section_key, default in _SECTION_DEFS
}

# Maps any accepted filter token (DB id, camelCase, or snake_case) -> response_dict_key
_FILTER_ALIASES: dict[str, str] = {
    **{resp_key: resp_key for resp_key, _, _ in _SECTION_DEFS},
    **{
        alias: resp_key
        for resp_key, section_key, _ in _SECTION_DEFS
        for alias in SECTION_KEYS[section_key]
    },
    "languages": "languages",
    "language_settings": "language_settings",
    "languageSettings": "language_settings",
}


def _resolve_setting_section(setting_id: str) -> tuple[str, Any]:
    """Resolve a setting ID or alias to its primary DB ID and default shape."""
    cleaned = setting_id.strip()
    if cleaned in _LANGUAGE_ALIASES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Languages are managed separately; use POST /api/v1/settings/languages",
        )
    resp_key = _FILTER_ALIASES.get(cleaned)
    if resp_key is None or resp_key not in _SECTION_BY_RESP_KEY:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Setting '{setting_id}' not found",
        )
    return _SECTION_BY_RESP_KEY[resp_key]


def _normalize_filter_tokens(ids: list[str] | None) -> list[str]:
    """Flatten repeated/comma-separated id query values while preserving order."""
    if not ids:
        return []
    tokens: list[str] = []
    for raw in ids:
        for part in raw.split(","):
            cleaned = part.strip()
            if cleaned:
                tokens.append(cleaned)
    return tokens


class SettingsAdminService:
    def __init__(
        self,
        app_settings_repo: AppSettingsRepository,
        language_repo: LanguageRepository,
        mobile_config_repo: MobileAppConfigRepository,
        coupon_repo: CouponRepository,
        nav_action_counts_repo: NavActionCountsRepository,
        audit_service: AdminAuditService,
    ) -> None:
        self.app_settings_repo = app_settings_repo
        self.language_repo = language_repo
        self.mobile_config_repo = mobile_config_repo
        self.coupon_repo = coupon_repo
        self.nav_action_counts_repo = nav_action_counts_repo
        self.audit_service = audit_service

    # --- Platform App Settings ---

    async def get_settings(self, ids: list[str] | None = None) -> dict[str, Any]:
        tokens = _normalize_filter_tokens(ids)
        requested_keys: set[str] | None = None
        if tokens:
            requested_keys = {
                _FILTER_ALIASES[tok] for tok in tokens if tok in _FILTER_ALIASES
            }

        def _get_section(row_map: dict[str, Any], keys: list[str], default: Any) -> Any:
            for k in keys:
                if k in row_map:
                    return redact_secrets(row_map[k])
            return default

        if requested_keys is None:
            all_rows = await self.app_settings_repo.list_all_settings()
            row_map = {r.id: r.data for r in all_rows}
            languages = await self.language_repo.list_languages()
            result = {
                resp_key: _get_section(row_map, SECTION_KEYS[section_key], default)
                for resp_key, section_key, default in _SECTION_DEFS
            }
            result["language_settings"] = languages
            result["languages"] = languages
            return result

        # Filtered fetch: only query requested DB rows and languages.
        db_ids = [
            db_id
            for resp_key, section_key, _ in _SECTION_DEFS
            if resp_key in requested_keys
            for db_id in SECTION_KEYS[section_key]
        ]
        row_map: dict[str, Any] = {}
        if db_ids:
            rows = await self.app_settings_repo.list_settings_by_ids(db_ids)
            row_map = {r.id: r.data for r in rows}

        result: dict[str, Any] = {}
        for resp_key, section_key, default in _SECTION_DEFS:
            if resp_key in requested_keys:
                result[resp_key] = _get_section(
                    row_map, SECTION_KEYS[section_key], default
                )

        if "languages" in requested_keys or "language_settings" in requested_keys:
            languages = await self.language_repo.list_languages()
            if "language_settings" in requested_keys:
                result["language_settings"] = languages
            if "languages" in requested_keys:
                result["languages"] = languages

        return result

    async def update_settings(
        self,
        payload: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        app_rows: list[AppSettingDomain] = []

        # 1. Update app_settings sections (accept camelCase, snake_case, or DB ids)
        for resp_key, section_field, _ in _SECTION_DEFS:
            aliases = SECTION_KEYS[section_field]
            val = next(
                (
                    payload[k]
                    for k in (section_field, resp_key, *aliases)
                    if k in payload and payload[k] is not None
                ),
                None,
            )
            if val is not None:
                # Upsert primary DB key
                primary_key = aliases[0]
                setting = await self.app_settings_repo.upsert_setting(
                    setting_id=primary_key,
                    data=val,
                )
                app_rows.append(setting)

        # 2. Update languages
        lang_settings = payload.get("language_settings") or payload.get("languageSettings")
        lang_rows: list[LanguageDomain] = []
        if lang_settings:
            for lang in lang_settings:
                # lang can be LanguageSettingItem or dict
                l_id = lang.id if hasattr(lang, "id") else lang.get("id")
                l_code = lang.code if hasattr(lang, "code") else lang.get("code")
                l_name = lang.name if hasattr(lang, "name") else lang.get("name")
                l_active = lang.active if hasattr(lang, "active") else lang.get("active", True)
                if l_code and l_name:
                    saved_lang = await self.language_repo.upsert_language(
                        id=l_id,
                        code=l_code,
                        name=l_name,
                        active=l_active,
                    )
                    lang_rows.append(saved_lang)

        # 3. Delete languages
        del_ids = payload.get("language_deleted_ids") or payload.get("languageDeletedIds")
        if del_ids:
            await self.language_repo.delete_languages(del_ids)

        await self.audit_service.log_action(
            action="settings.update",
            resource_type="app_settings",
            resource_id="multi_section",
            summary=f"Updated settings sections: {list(payload.keys())}",
            metadata={"sections": list(payload.keys())},
            ctx=ctx,
        )

        return {
            "app_rows": app_rows,
            "language_rows": lang_rows,
        }

    async def update_setting(
        self,
        setting_id: str,
        data: dict[str, Any] | list[dict[str, Any]],
        ctx: AdminContext | None = None,
    ) -> AppSettingDomain:
        """Upsert a single known app_settings section by ID or alias."""
        primary_key, default = _resolve_setting_section(setting_id)
        expects_list = isinstance(default, list)
        if expects_list and not isinstance(data, list):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Setting '{primary_key}' requires a list payload",
            )
        if not expects_list and not isinstance(data, dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Setting '{primary_key}' requires an object payload",
            )

        if isinstance(data, dict):
            # GET returns the section with secret keys removed, so a full-section save
            # from the admin app would delete the stored secrets. Keep them.
            existing = await self.app_settings_repo.get_setting_by_id(primary_key)
            existing_data = existing.data if existing else None
            if isinstance(existing_data, dict):
                kept = {
                    key: value
                    for key, value in existing_data.items()
                    if _is_secret_key(str(key)) and key not in data
                }
                if kept:
                    data = {**data, **kept}

        setting = await self.app_settings_repo.upsert_setting(
            setting_id=primary_key,
            data=data,
        )
        await self.audit_service.log_action(
            action="settings.update",
            resource_type="app_settings",
            resource_id=primary_key,
            summary=f"Updated setting '{primary_key}'",
            metadata={"setting_id": primary_key, "requested_id": setting_id},
            ctx=ctx,
        )
        return AppSettingDomain(
            id=setting.id,
            data=redact_secrets(setting.data),
            updated_at=setting.updated_at,
        )

    async def bulk_mutate_languages(
        self,
        upserts: list[Any] | None,
        inserts: list[Any] | None,
        delete_ids: list[UUID] | None,
        ctx: AdminContext | None = None,
    ) -> None:
        items = (upserts or []) + (inserts or [])
        for lang in items:
            l_id = lang.id if hasattr(lang, "id") else lang.get("id")
            l_code = lang.code if hasattr(lang, "code") else lang.get("code")
            l_name = lang.name if hasattr(lang, "name") else lang.get("name")
            l_active = lang.active if hasattr(lang, "active") else lang.get("active", True)
            if l_code and l_name:
                await self.language_repo.upsert_language(
                    id=l_id, code=l_code, name=l_name, active=l_active
                )

        if delete_ids:
            await self.language_repo.delete_languages(delete_ids)

        await self.audit_service.log_action(
            action="languages.bulk_mutate",
            resource_type="languages",
            resource_id="languages_bulk",
            summary=f"Bulk mutate languages: {len(items)} updated, {len(delete_ids or [])} deleted",
            ctx=ctx,
        )

    # --- Mobile App Config ---

    async def list_mobile_app_configs(self) -> list[MobileAppConfigDomain]:
        return await self.mobile_config_repo.list_configs()

    async def update_mobile_app_config(
        self,
        app_key: str,
        updates: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> MobileAppConfigDomain:
        cfg = await self.mobile_config_repo.update_config(app_key=app_key, updates=updates)
        if not cfg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Mobile app config for '{app_key}' not found",
            )
        await self.audit_service.log_action(
            action="mobile_app_config.update",
            resource_type="mobile_app_config",
            resource_id=app_key,
            summary=f"Updated mobile app config for '{app_key}'",
            metadata=updates,
            ctx=ctx,
        )
        return cfg

    # --- Nav Action Counts ---

    async def get_nav_action_counts(self) -> NavActionCountsDomain:
        return await self.nav_action_counts_repo.get_aggregated_counts()

    # --- Coupons ---

    async def list_coupons(self) -> list[CouponDomain]:
        return await self.coupon_repo.list_coupons()

    async def get_coupon(self, coupon_id: int) -> CouponDomain:
        c = await self.coupon_repo.get_coupon_by_id(coupon_id)
        if not c:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Coupon {coupon_id} not found",
            )
        return c

    async def create_coupon(
        self,
        data: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> CouponDomain:
        existing = await self.coupon_repo.get_by_code(data["code"])
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Coupon with code '{data['code']}' already exists",
            )
        coupon = await self.coupon_repo.create_coupon(data)
        await self.audit_service.log_action(
            action="coupon.create",
            resource_type="coupon",
            resource_id=str(coupon.id),
            summary=f"Created coupon '{coupon.code}' ({coupon.amount})",
            ctx=ctx,
        )
        return coupon

    async def update_coupon(
        self,
        coupon_id: int,
        updates: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> CouponDomain:
        await self.get_coupon(coupon_id)
        updated = await self.coupon_repo.update_coupon(coupon_id, updates)
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Coupon {coupon_id} not found",
            )
        await self.audit_service.log_action(
            action="coupon.update",
            resource_type="coupon",
            resource_id=str(coupon_id),
            summary=f"Updated coupon {coupon_id}",
            metadata=updates,
            ctx=ctx,
        )
        return updated

    async def delete_coupon(
        self,
        coupon_id: int,
        ctx: AdminContext | None = None,
    ) -> None:
        await self.get_coupon(coupon_id)
        await self.coupon_repo.delete_coupon(coupon_id)
        await self.audit_service.log_action(
            action="coupon.delete",
            resource_type="coupon",
            resource_id=str(coupon_id),
            summary=f"Deleted coupon {coupon_id}",
            ctx=ctx,
        )

