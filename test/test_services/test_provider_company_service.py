"""Unit tests for ProviderCompanyService."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.provider import ProviderCompanyService
from app.domain.exceptions import (
    CompanyAlreadyExistsError,
    CompanyNotFoundError,
    CompanyValidationError,
)
from app.domain.provider import CompanyDomain


@pytest.fixture
def mock_company_repo():
    return AsyncMock()


@pytest.fixture
def company_service(mock_company_repo):
    return ProviderCompanyService(mock_company_repo)


@pytest.mark.asyncio
async def test_create_company_success_conflict_and_validation(company_service, mock_company_repo):
    prov_id = uuid4()
    mock_company_repo.get_by_provider_id.return_value = None
    mock_company_repo.create_company.return_value = CompanyDomain(
        id=uuid4(), provider_id=prov_id, name="Dawit Plumbing LLC"
    )

    created = await company_service.create_company(prov_id, {"name": "Dawit Plumbing LLC"})
    assert created.name == "Dawit Plumbing LLC"

    with pytest.raises(CompanyValidationError):
        await company_service.create_company(prov_id, {"industry": "Plumbing"})

    mock_company_repo.get_by_provider_id.return_value = created
    with pytest.raises(CompanyAlreadyExistsError):
        await company_service.create_company(prov_id, {"name": "Duplicate"})


@pytest.mark.asyncio
async def test_update_and_delete_company(company_service, mock_company_repo):
    prov_id = uuid4()
    existing = CompanyDomain(id=uuid4(), provider_id=prov_id, name="Dawit Plumbing")
    mock_company_repo.get_by_provider_id.return_value = existing
    mock_company_repo.update_company.return_value = CompanyDomain(
        id=existing.id, provider_id=prov_id, name="Dawit Plumbing", industry="Home Services"
    )

    updated = await company_service.update_company(prov_id, {"industry": "Home Services"})
    assert updated.industry == "Home Services"

    mock_company_repo.delete_by_provider_id.return_value = True
    await company_service.delete_company(prov_id)

    mock_company_repo.delete_by_provider_id.return_value = False
    with pytest.raises(CompanyNotFoundError):
        await company_service.delete_company(prov_id)
