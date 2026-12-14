"""Unit tests for CustomerOffersService, ProviderOffersService, and shared ServiceOfferService."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.customer import CustomerOffersService
from app.core.services.provider import ProviderOffersService
from app.core.services.service_offer_service import ServiceOfferService
from app.domain.booking import BookingDomain
from app.domain.catalog import ServiceDomain
from app.domain.exceptions import (
    EntityConflictError,
    EntityNotFoundError,
    PermissionDeniedError,
    ServiceOfferConflictError,
    ServiceOfferNotFoundError,
    ServiceOfferPermissionError,
    ServiceOfferStateError,
    ServiceOfferValidationError,
    ValidationError,
)
from app.domain.offer import ServiceOfferDomain


@pytest.fixture
def mock_offer_repo():
    return AsyncMock()


@pytest.fixture
def mock_service_repo():
    return AsyncMock()


@pytest.fixture
def mock_booking_repo():
    return AsyncMock()


@pytest.fixture
def customer_offers_service(mock_offer_repo, mock_service_repo):
    return CustomerOffersService(
        offer_repo=mock_offer_repo,
        service_repo=mock_service_repo,
    )


@pytest.fixture
def provider_offers_service(mock_offer_repo, mock_booking_repo):
    return ProviderOffersService(
        offer_repo=mock_offer_repo,
        booking_repo=mock_booking_repo,
    )


@pytest.fixture
def shared_offer_service(mock_offer_repo, mock_booking_repo):
    return ServiceOfferService(
        offer_repo=mock_offer_repo,
        booking_repo=mock_booking_repo,
    )


# ======================== CustomerOffersService ========================


@pytest.mark.asyncio
async def test_create_offer_success(
    customer_offers_service, mock_offer_repo, mock_service_repo
):
    cust_id = uuid4()
    prov_id = uuid4()
    srv_id = uuid4()

    mock_service_repo.get_by_id.return_value = ServiceDomain(
        id=srv_id,
        provider_id=prov_id,
        service_name="Custom Electrical Installation",
        approved=True,
        allows_custom_offer=True,
    )
    mock_offer_repo.has_pending_offer.return_value = False
    mock_offer_repo.create_offer.return_value = ServiceOfferDomain(
        id=uuid4(),
        service_id=str(srv_id),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=800.0,
        status="pending",
    )

    payload = {
        "service_id": str(srv_id),
        "provider_id": str(prov_id),
        "offered_price": 800.0,
        "service_description": "Full home electrical wiring inspection",
        "booking_address": {"city": "Addis Ababa"},
    }
    created = await customer_offers_service.create_offer(
        customer_id=cust_id, payload=payload
    )
    assert created.offered_price == 800.0
    mock_offer_repo.create_offer.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_offer_service_guards(
    customer_offers_service, mock_offer_repo, mock_service_repo
):
    cust_id = uuid4()
    srv_id = uuid4()
    prov_id = uuid4()

    base_payload = {
        "service_id": str(srv_id),
        "provider_id": str(prov_id),
        "offered_price": 500.0,
        "service_description": "Custom haircut",
        "booking_address": {"city": "Addis Ababa"},
    }

    # Disallows custom offer
    mock_service_repo.get_by_id.return_value = ServiceDomain(
        id=srv_id,
        provider_id=prov_id,
        service_name="Fixed Standard Haircut",
        approved=True,
        allows_custom_offer=False,
    )
    with pytest.raises(ValidationError, match="does not allow custom pricing"):
        await customer_offers_service.create_offer(
            customer_id=cust_id, payload=base_payload
        )

    # Unapproved / inactive service
    mock_service_repo.get_by_id.return_value = ServiceDomain(
        id=srv_id,
        provider_id=prov_id,
        approved=False,
        allows_custom_offer=True,
    )
    with pytest.raises(ServiceOfferValidationError, match="unavailable"):
        await customer_offers_service.create_offer(
            customer_id=cust_id, payload=base_payload
        )

    # Provider mismatch
    mock_service_repo.get_by_id.return_value = ServiceDomain(
        id=srv_id,
        provider_id=uuid4(),
        approved=True,
        allows_custom_offer=True,
    )
    with pytest.raises(ServiceOfferValidationError, match="does not match"):
        await customer_offers_service.create_offer(
            customer_id=cust_id, payload=base_payload
        )

    # Duplicate pending offer
    mock_service_repo.get_by_id.return_value = ServiceDomain(
        id=srv_id,
        provider_id=prov_id,
        approved=True,
        allows_custom_offer=True,
    )
    mock_offer_repo.has_pending_offer.return_value = True
    with pytest.raises(EntityConflictError, match="already have a pending offer"):
        await customer_offers_service.create_offer(
            customer_id=cust_id, payload=base_payload
        )


@pytest.mark.asyncio
async def test_customer_cancel_offer_guards(customer_offers_service, mock_offer_repo):
    offer_id = uuid4()
    cust_id = uuid4()

    mock_offer_repo.get_by_id.return_value = ServiceOfferDomain(
        id=offer_id,
        service_id=str(uuid4()),
        customer_id=str(cust_id),
        provider_id=str(uuid4()),
        offered_price=500.0,
        status="accepted",
    )
    with pytest.raises(ServiceOfferStateError):
        await customer_offers_service.cancel_offer(offer_id, cust_id)

    with pytest.raises(ServiceOfferPermissionError):
        await customer_offers_service.cancel_offer(offer_id, uuid4())


# ======================== ProviderOffersService ========================


@pytest.mark.asyncio
async def test_accept_and_book_creates_booking(
    provider_offers_service, mock_offer_repo, mock_booking_repo
):
    offer_id = uuid4()
    prov_id = uuid4()
    cust_id = uuid4()
    srv_id = uuid4()

    offer = ServiceOfferDomain(
        id=offer_id,
        service_id=str(srv_id),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=950.0,
        status="pending",
        service_description="Complex Plumbing Work",
        booking_address={"address": "Bole, Addis Ababa"},
    )
    mock_offer_repo.get_by_id_for_update.return_value = offer

    booking_id = uuid4()
    mock_booking_repo.upsert_booking.return_value = BookingDomain(
        id=booking_id,
        provider_id=prov_id,
        customer_id=cust_id,
        service_name="Complex Plumbing Work",
        price=950.0,
        total_amount=950.0,
        status="accepted",
    )

    booking = await provider_offers_service.accept_and_book(offer_id, prov_id)
    assert booking.id == booking_id
    assert booking.status == "accepted"
    mock_booking_repo.upsert_booking.assert_awaited_once()
    assert mock_booking_repo.upsert_booking.call_args.kwargs["commit"] is False
    mock_offer_repo.update_status.assert_awaited_once_with(offer_id, "accepted")
    mock_offer_repo.attach_booking.assert_awaited_once_with(offer_id, str(booking_id))


@pytest.mark.asyncio
async def test_accept_and_book_rejects_expired_and_wrong_provider(
    provider_offers_service, mock_offer_repo
):
    offer_id = uuid4()
    prov_id = uuid4()

    mock_offer_repo.get_by_id_for_update.return_value = ServiceOfferDomain(
        id=offer_id,
        service_id=str(uuid4()),
        customer_id=str(uuid4()),
        provider_id=str(prov_id),
        offered_price=500.0,
        status="pending",
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )

    with pytest.raises(ServiceOfferPermissionError):
        await provider_offers_service.accept_and_book(offer_id, uuid4())

    with pytest.raises(ServiceOfferStateError, match="expired"):
        await provider_offers_service.accept_and_book(offer_id, prov_id)


# ======================== Shared ServiceOfferService ========================


@pytest.mark.asyncio
async def test_shared_offer_dual_role_and_attach_guards(
    shared_offer_service, mock_offer_repo, mock_booking_repo
):
    offer_id = uuid4()
    cust_id = uuid4()
    prov_id = uuid4()
    booking_id = uuid4()

    offer = ServiceOfferDomain(
        id=offer_id,
        service_id=str(uuid4()),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=700.0,
        status="accepted",
    )
    mock_offer_repo.get_by_id_enriched.return_value = offer
    mock_offer_repo.get_by_booking_id.return_value = offer

    # Dual-role user acting as the provider on this offer (customer_id belongs to someone else)
    res = await shared_offer_service.get_offer_for_actor(
        offer_id,
        roles=["customer", "provider"],
        customer_id=uuid4(),
        provider_id=prov_id,
    )
    assert res.id == offer_id

    # Non-owner rejected
    with pytest.raises(PermissionDeniedError):
        await shared_offer_service.get_by_booking_for_actor(
            str(booking_id),
            roles=["customer"],
            customer_id=uuid4(),
        )

    # attach_booking requires accepted status & matching booking
    mock_offer_repo.get_by_id.return_value = ServiceOfferDomain(
        id=offer_id,
        service_id=str(uuid4()),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=700.0,
        status="pending",
    )
    with pytest.raises(ServiceOfferConflictError, match="must be accepted"):
        await shared_offer_service.attach_booking(
            offer_id, str(booking_id), roles=["provider"], provider_id=prov_id
        )

    mock_offer_repo.get_by_id.return_value = offer
    mock_booking_repo.get_by_id.return_value = None
    with pytest.raises(EntityNotFoundError):
        await shared_offer_service.attach_booking(
            offer_id, str(booking_id), roles=["provider"], provider_id=prov_id
        )

    mock_booking_repo.get_by_id.return_value = BookingDomain(
        id=booking_id, provider_id=uuid4(), customer_id=cust_id
    )
    with pytest.raises(ServiceOfferConflictError, match="does not match"):
        await shared_offer_service.attach_booking(
            offer_id, str(booking_id), roles=["provider"], provider_id=prov_id
        )

    mock_booking_repo.get_by_id.return_value = BookingDomain(
        id=booking_id, provider_id=prov_id, customer_id=cust_id
    )
    mock_offer_repo.attach_booking.return_value = ServiceOfferDomain(
        id=offer_id,
        service_id=offer.service_id,
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=700.0,
        status="accepted",
        booking_id=str(booking_id),
    )
    attached = await shared_offer_service.attach_booking(
        offer_id, str(booking_id), roles=["provider"], provider_id=prov_id
    )
    assert attached.booking_id == str(booking_id)
