"""Unit tests for ProviderProfileService."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.provider import ProviderProfileService
from app.domain.exceptions import (
    InvalidProviderPhoneError,
    ProviderNotFoundError,
    ValidationError,
)
from app.domain.provider import ProviderDomain


@pytest.fixture
def mock_provider_repo():
    return AsyncMock()


@pytest.fixture
def profile_service(mock_provider_repo):
    return ProviderProfileService(mock_provider_repo)


@pytest.mark.asyncio
async def test_get_profile_success_and_not_found(profile_service, mock_provider_repo):
    prov_id = uuid4()
    mock_provider_repo.get_by_id.return_value = ProviderDomain(
        id=prov_id,
        user_id=uuid4(),
        first_name="Dawit",
        last_name="Kebede",
        phone_number="+251911333333",
    )

    profile = await profile_service.get_profile(prov_id)
    assert profile.id == prov_id
    assert profile.full_name == "Dawit Kebede"

    mock_provider_repo.get_by_id.return_value = None
    with pytest.raises(ProviderNotFoundError):
        await profile_service.get_profile(uuid4())


@pytest.mark.asyncio
async def test_lookup_profile_by_id_phone_and_missing_params(profile_service, mock_provider_repo):
    prov_id = uuid4()
    domain = ProviderDomain(id=prov_id, user_id=uuid4(), phone_number="+251911333333")
    mock_provider_repo.get_by_id.return_value = domain
    mock_provider_repo.get_by_phone.return_value = domain

    assert (await profile_service.lookup_profile(provider_id=prov_id)).id == prov_id
    assert (await profile_service.lookup_profile(phone="0911333333")).id == prov_id

    with pytest.raises(ValidationError):
        await profile_service.lookup_profile()

    with pytest.raises(InvalidProviderPhoneError):
        await profile_service.get_profile_by_phone("   ")


@pytest.mark.asyncio
async def test_update_and_archive_profile(profile_service, mock_provider_repo):
    prov_id = uuid4()
    updated = ProviderDomain(id=prov_id, user_id=uuid4(), first_name="Updated")
    mock_provider_repo.update_provider.return_value = updated
    mock_provider_repo.archive.return_value = updated

    res = await profile_service.update_profile(prov_id, {"first_name": "Updated", "banner": None})
    assert res.first_name == "Updated"
    mock_provider_repo.update_provider.assert_awaited_once_with(prov_id, {"first_name": "Updated"})

    archived = await profile_service.archive_profile(prov_id)
    assert archived.id == prov_id

    mock_provider_repo.archive.return_value = None
    with pytest.raises(ProviderNotFoundError):
        await profile_service.archive_profile(prov_id)
