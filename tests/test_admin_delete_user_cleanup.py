"""Unit tests for admin delete cleanup of linked user accounts."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.services.admin.customer_service import CustomerAdminService
from app.core.services.admin.provider_service import ProviderAdminService
from app.persistence.repositories.auth_repo import AuthRepository


@pytest.mark.asyncio
async def test_admin_delete_provider_soft_deletes_unlinked_user() -> None:
    provider_id = uuid4()
    user_id = uuid4()

    provider_repo = MagicMock()
    provider_repo.session = MagicMock()
    provider_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(id=provider_id, user_id=user_id, full_name="Test Provider")
    )
    provider_repo.delete = AsyncMock(return_value=True)

    auth_repo = MagicMock()
    auth_repo.soft_delete_user_if_unlinked = AsyncMock(return_value=True)

    audit_service = MagicMock()
    audit_service.log_action = AsyncMock()

    service = ProviderAdminService(
        provider_repo=provider_repo,
        bank_repo=MagicMock(),
        company_repo=MagicMock(),
        delivery_repo=MagicMock(),
        audit_service=audit_service,
        fcm_service=MagicMock(),
        auth_repo=auth_repo,
    )

    await service.delete_provider(provider_id)

    provider_repo.delete.assert_awaited_once_with(provider_id)
    auth_repo.soft_delete_user_if_unlinked.assert_awaited_once_with(user_id)
    audit_service.log_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_delete_customer_soft_deletes_unlinked_user() -> None:
    customer_id = uuid4()
    user_id = uuid4()

    customer_repo = MagicMock()
    customer_repo.session = MagicMock()
    customer_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(id=customer_id, user_id=user_id, full_name="Test Customer")
    )
    customer_repo.get_stats = AsyncMock(return_value=SimpleNamespace())
    customer_repo.delete = AsyncMock(return_value=True)

    auth_repo = MagicMock()
    auth_repo.soft_delete_user_if_unlinked = AsyncMock(return_value=True)

    audit_service = MagicMock()
    audit_service.log_action = AsyncMock()

    service = CustomerAdminService(
        customer_repo=customer_repo,
        provider_repo=MagicMock(),
        audit_service=audit_service,
        fcm_service=MagicMock(),
        auth_repo=auth_repo,
    )

    await service.delete_customer(customer_id)

    customer_repo.delete.assert_awaited_once_with(customer_id)
    auth_repo.soft_delete_user_if_unlinked.assert_awaited_once_with(user_id)
    audit_service.log_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_soft_delete_user_if_unlinked_skips_when_profile_remains() -> None:
    user_id = uuid4()
    repo = AuthRepository(MagicMock())
    repo.has_linked_profiles = AsyncMock(return_value=True)  # type: ignore[method-assign]
    repo.soft_delete_user = AsyncMock(return_value=True)  # type: ignore[method-assign]
    repo.revoke_refresh_tokens = AsyncMock()  # type: ignore[method-assign]

    result = await repo.soft_delete_user_if_unlinked(user_id)

    assert result is False
    repo.soft_delete_user.assert_not_called()
    repo.revoke_refresh_tokens.assert_not_called()


@pytest.mark.asyncio
async def test_soft_delete_user_if_unlinked_deletes_and_revokes_when_unlinked() -> None:
    user_id = uuid4()
    repo = AuthRepository(MagicMock())
    repo.has_linked_profiles = AsyncMock(return_value=False)  # type: ignore[method-assign]
    repo.soft_delete_user = AsyncMock(return_value=True)  # type: ignore[method-assign]
    repo.revoke_refresh_tokens = AsyncMock()  # type: ignore[method-assign]

    result = await repo.soft_delete_user_if_unlinked(user_id)

    assert result is True
    repo.soft_delete_user.assert_awaited_once_with(user_id)
    repo.revoke_refresh_tokens.assert_awaited_once_with(user_id)
