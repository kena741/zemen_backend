from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import create_app
from app.core.auth.jwt import decode_token, hash_refresh_token
from app.core.security.admin_deps import AdminContext, get_admin_context
from app.core.security.admin_permissions import (
    has_permission,
    resolve_role_permissions,
)
from app.core.services.admin.auth_service import AdminAuthService
from app.core.services.admin_audit import sanitize_metadata
from app.domain.auth import AdminUserDomain


def _ctx(permissions: list[str]) -> AdminContext:
    return AdminContext(
        admin_id=uuid4(),
        user_id=uuid4(),
        email=None,
        full_name=None,
        role="custom",
        permissions=permissions,
    )


def test_wildcards_match_like_lolelink():
    assert has_permission(["*"], "finance:write")
    assert has_permission(["providers:*"], "providers:verify")
    assert not has_permission(["providers:*"], "services:write")
    assert not has_permission(["providers:read"], "providers:verify")


def test_system_role_denylist_applies_to_db_grants():
    assert "services:write" not in resolve_role_permissions("viewer", ["services:write", "*"])
    assert resolve_role_permissions("viewer", ["services:write", "*"]) == []
    support = resolve_role_permissions("support_admin", ["documents:read", "providers:verify"])
    assert support == ["providers:verify"]


def test_empty_db_permissions_fall_back_to_defaults():
    assert resolve_role_permissions("finance_admin", []) == ["finance:read", "finance:write"]
    assert resolve_role_permissions("unknown_role", None) == []


def test_metadata_redacts_secrets():
    out = sanitize_metadata({"token": "x", "nested": {"newPassword": "y", "ok": 1}, "service_role_key": "z"})
    assert out == {"token": "[redacted]", "nested": {"newPassword": "[redacted]", "ok": 1}, "service_role_key": "[redacted]"}


def test_admin_routes_require_bearer():
    client = TestClient(create_app())
    assert client.get("/api/v1/admin/me").status_code == 401
    assert client.post(f"/api/v1/admin/services/{uuid4()}/approve").status_code == 401


def test_permission_gate_rejects_before_touching_db():
    app = create_app()
    app.dependency_overrides[get_admin_context] = lambda: _ctx(["services:read"])
    client = TestClient(app)
    assert client.post(f"/api/v1/admin/services/{uuid4()}/approve").status_code == 403
    assert (
        client.post(f"/api/v1/admin/verify-documents/{uuid4()}/reject", json={"reason": "blurry"}).status_code
        == 403
    )


@pytest.mark.asyncio
async def test_admin_refresh_rotates_token_and_preserves_admin_role():
    now = datetime.now(timezone.utc)
    user_id = uuid4()
    admin_domain = AdminUserDomain(
        id=uuid4(),
        user_id=user_id,
        email="admin@zemen.et",
        full_name="Super Admin",
        role="super_admin",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    user_entity = SimpleNamespace(id=user_id, email="admin@zemen.et", is_active=True)

    raw_old = "admin-refresh-token-1"
    token_row = SimpleNamespace(
        id=uuid4(),
        user_id=user_id,
        token_hash=hash_refresh_token(raw_old),
        expires_at=now + timedelta(days=7),
        revoked_at=None,
    )

    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[
            MagicMock(scalar_one_or_none=MagicMock(return_value=token_row)),
            MagicMock(),
        ]
    )
    session.add = MagicMock()
    session.flush = AsyncMock()

    admin_user_repo = MagicMock()
    admin_user_repo.session = session
    admin_user_repo.get_with_user_by_user_id = AsyncMock(return_value=(admin_domain, user_entity))

    service = AdminAuthService(admin_user_repo=admin_user_repo, admin_role_repo=MagicMock())
    result = await service.refresh_admin(raw_old)

    assert result.refresh_token != raw_old
    claims = decode_token(result.access_token)
    assert claims["sub"] == str(user_id)
    assert claims["admin_role"] == "super_admin"

    # Disabled admin is rejected with 403
    disabled_admin = AdminUserDomain(
        id=admin_domain.id,
        user_id=user_id,
        email=admin_domain.email,
        full_name=admin_domain.full_name,
        role=admin_domain.role,
        is_active=False,
        created_at=now,
        updated_at=now,
    )
    session.execute = AsyncMock(
        return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=token_row))
    )
    admin_user_repo.get_with_user_by_user_id = AsyncMock(return_value=(disabled_admin, user_entity))
    with pytest.raises(HTTPException) as exc_disabled:
        await service.refresh_admin(raw_old)
    assert exc_disabled.value.status_code == 403
