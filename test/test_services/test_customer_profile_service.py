"""Unit tests for CustomerProfileService business logic and validation."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.customer import CustomerProfileService
from app.domain.customer import CustomerDomain
from app.domain.exceptions import (
    CustomerEmailConflictError,
    CustomerNotFoundError,
    CustomerPhoneConflictError,
    EntityConflictError,
    EntityNotFoundError,
    InvalidCustomerEmailError,
    InvalidCustomerFcmTokenError,
    InvalidCustomerPhoneError,
    ValidationError,
)


@pytest.fixture
def mock_customer_repo():
    return AsyncMock()


@pytest.fixture
def customer_service(mock_customer_repo):
    return CustomerProfileService(mock_customer_repo)


@pytest.mark.asyncio
async def test_get_profile_success(customer_service, mock_customer_repo):
    cust_id = uuid4()
    mock_customer_repo.get_by_id.return_value = CustomerDomain(
        id=cust_id,
        first_name="Sara",
        last_name="Tadesse",
        phone="+251911223344",
    )

    profile = await customer_service.get_profile(cust_id)
    assert profile.id == cust_id
    assert profile.full_name == "Sara Tadesse"


@pytest.mark.asyncio
async def test_get_profile_not_found(customer_service, mock_customer_repo):
    mock_customer_repo.get_by_id.return_value = None
    with pytest.raises(CustomerNotFoundError):
        await customer_service.get_profile(uuid4())


@pytest.mark.asyncio
async def test_update_profile_phone_conflict(customer_service, mock_customer_repo):
    cust_id = uuid4()
    mock_customer_repo.is_phone_registered.return_value = True

    with pytest.raises(CustomerPhoneConflictError):
        await customer_service.update_profile(cust_id, {"phone": "0911998877"})


@pytest.mark.asyncio
async def test_update_profile_email_conflict(customer_service, mock_customer_repo):
    cust_id = uuid4()
    mock_customer_repo.is_email_registered.return_value = True

    with pytest.raises(CustomerEmailConflictError):
        await customer_service.update_profile(cust_id, {"email": "dup@example.com"})


@pytest.mark.asyncio
async def test_update_profile_validation_errors(customer_service):
    cust_id = uuid4()
    with pytest.raises(InvalidCustomerPhoneError):
        await customer_service.update_profile(cust_id, {"phone": "   "})
    with pytest.raises(InvalidCustomerEmailError):
        await customer_service.update_profile(cust_id, {"email": "   "})
    with pytest.raises(InvalidCustomerFcmTokenError):
        await customer_service.update_profile(cust_id, {"fcm_token": "   "})


@pytest.mark.asyncio
async def test_update_profile_success(customer_service, mock_customer_repo):
    cust_id = uuid4()
    mock_customer_repo.is_phone_registered.return_value = False
    mock_customer_repo.is_email_registered.return_value = False
    mock_customer_repo.update_customer.return_value = CustomerDomain(
        id=cust_id,
        first_name="Sara",
        last_name="Updated",
        phone="+251911223344",
        email="sara.new@example.com",
    )

    updated = await customer_service.update_profile(
        cust_id,
        {"last_name": "Updated", "email": " Sara.New@example.com ", "fcm_token": " tok_123 "},
    )
    assert updated.last_name == "Updated"
    mock_customer_repo.update_customer.assert_called_once_with(
        cust_id,
        {"last_name": "Updated", "email": "sara.new@example.com", "fcm_token": "tok_123"},
    )


@pytest.mark.asyncio
async def test_archive_profile_success_and_not_found(customer_service, mock_customer_repo):
    cust_id = uuid4()
    mock_customer_repo.archive.return_value = CustomerDomain(
        id=cust_id,
        first_name="Sara",
        last_name="Tadesse",
        phone="+251911223344",
    )
    archived = await customer_service.archive_profile(cust_id)
    assert archived.id == cust_id
    mock_customer_repo.archive.assert_awaited_once_with(cust_id, True)

    mock_customer_repo.archive.return_value = None
    with pytest.raises(CustomerNotFoundError):
        await customer_service.archive_profile(cust_id)


@pytest.mark.asyncio
async def test_lookup_profile_filters_and_errors(customer_service, mock_customer_repo):
    cust_id = uuid4()
    domain = CustomerDomain(
        id=cust_id,
        first_name="Sara",
        last_name="Tadesse",
        phone="+251911223344",
        email="sara@example.com",
    )
    mock_customer_repo.get_by_id.return_value = domain
    mock_customer_repo.get_by_phone.return_value = domain
    mock_customer_repo.get_by_email.return_value = domain

    assert (await customer_service.lookup_profile(customer_id=cust_id)).id == cust_id
    assert (await customer_service.lookup_profile(phone="+251911223344")).id == cust_id
    assert (await customer_service.lookup_profile(email=" Sara@example.com ")).id == cust_id

    with pytest.raises(ValidationError):
        await customer_service.lookup_profile()

    with pytest.raises(InvalidCustomerPhoneError):
        await customer_service.lookup_profile(phone="   ")

    with pytest.raises(InvalidCustomerEmailError):
        await customer_service.lookup_profile(email="   ")

    mock_customer_repo.get_by_phone.return_value = None
    with pytest.raises(CustomerNotFoundError):
        await customer_service.lookup_profile(phone="+251900000000")

    mock_customer_repo.get_by_email.return_value = None
    with pytest.raises(CustomerNotFoundError):
        await customer_service.lookup_profile(email="missing@example.com")

