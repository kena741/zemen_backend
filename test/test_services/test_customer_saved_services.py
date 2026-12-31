"""Unit tests for CustomerSavedServicesService."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.customer import CustomerSavedServicesService
from app.domain.exceptions import EntityNotFoundError


@pytest.fixture
def mock_saved_repo():
    return AsyncMock()


@pytest.fixture
def saved_service(mock_saved_repo):
    return CustomerSavedServicesService(mock_saved_repo)


@pytest.mark.asyncio
async def test_list_for_customer_empty_when_no_container(saved_service, mock_saved_repo):
    mock_saved_repo.get_container.return_value = None
    assert await saved_service.list_for_customer(uuid4()) == []


@pytest.mark.asyncio
async def test_list_for_customer_serializes_details(saved_service, mock_saved_repo):
    cust_id = uuid4()
    parent_id = uuid4()
    detail_id = uuid4()
    mock_saved_repo.get_container.return_value = SimpleNamespace(id=parent_id, customer_id=cust_id)
    mock_saved_repo.list_details.return_value = [
        SimpleNamespace(
            id=detail_id,
            service_name="AC Repair",
            description="Split AC",
            price=900.0,
            service_images=["https://example.com/ac.jpg"],
            category_id="cat-1",
            category_model_id="cat-1",
            category_name="HVAC",
            category_image=None,
            category_active=True,
            sub_category_id="sub-1",
            sub_category_model=None,
        )
    ]

    items = await saved_service.list_for_customer(cust_id)
    assert len(items) == 1
    assert items[0]["id"] == detail_id
    assert items[0]["service_name"] == "AC Repair"
    assert items[0]["category_model"]["categoryName"] == "HVAC"


@pytest.mark.asyncio
async def test_delete_detail_not_found_raises(saved_service, mock_saved_repo):
    mock_saved_repo.get_container.return_value = SimpleNamespace(id=uuid4())
    mock_saved_repo.delete_detail.return_value = False
    with pytest.raises(EntityNotFoundError):
        await saved_service.delete_detail(uuid4(), uuid4())
