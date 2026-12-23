"""Integration tests for Mobile Custom Job Requests and Service Offers APIs."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.api.v1.routers.customer.deps import (
    get_customer_jobs_service,
    get_customer_offers_service,
)
from app.api.v1.routers.jobs import get_job_request_service
from app.api.v1.routers.offers import get_service_offer_service
from app.api.v1.routers.provider.deps import (
    get_provider_jobs_service,
    get_provider_offers_service,
)
from app.core.security.deps import (
    AuthContext,
    require_customer_profile,
    require_provider_profile,
)
from app.domain.booking import BookingDomain
from app.domain.crm import JobRequestDomain
from app.domain.exceptions import (
    JobRequestPermissionError,
    JobRequestStateError,
    ServiceOfferPermissionError,
)
from app.domain.offer import ServiceOfferDomain


@pytest.fixture
def mock_customer_jobs_service():
    return AsyncMock()


@pytest.fixture
def mock_provider_jobs_service():
    return AsyncMock()


@pytest.fixture
def mock_shared_job_service():
    return AsyncMock()


@pytest.fixture
def mock_offer_service():
    return AsyncMock()


@pytest.fixture
def mock_customer_offers_service():
    return AsyncMock()


@pytest.fixture
def mock_provider_offers_service():
    return AsyncMock()


def test_customer_job_requests_flow(api_client, mock_customer_jobs_service, mock_shared_job_service):
    user_id = uuid4()
    cust_id = uuid4()
    job_id = str(uuid4())

    job_domain = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        title="Custom Carpentry",
        description="Build custom shelves",
        price="1200",
    )
    mock_customer_jobs_service.create_job.return_value = job_domain
    mock_customer_jobs_service.list_jobs.return_value = [job_domain]
    mock_customer_jobs_service.get_job.return_value = job_domain
    mock_customer_jobs_service.update_job.return_value = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        title="Updated Carpentry",
        description="Build custom shelves",
        price="1500",
    )
    mock_customer_jobs_service.close_job.return_value = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        title="Updated Carpentry",
        status="rejected",
        accepted=False,
    )
    mock_customer_jobs_service.accept_bid.return_value = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        provider_id=uuid4(),
        title="Updated Carpentry",
        status="accepted",
        accepted=True,
        bid_price="1500",
    )
    mock_shared_job_service.get_job_for_actor.return_value = job_domain

    ctx = AuthContext(
        user_id=user_id,
        email="customer@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_jobs_service] = lambda: mock_customer_jobs_service
    client.app.dependency_overrides[get_job_request_service] = lambda: mock_shared_job_service

    # Create job request with camelCase payload
    payload = {
        "title": "Custom Carpentry",
        "description": "Build custom shelves",
        "price": "1200",
        "bidPrice": "0",
    }
    res_create = client.post("/api/v1/customers/me/jobs", json=payload)
    assert res_create.status_code == 201
    assert res_create.json()["title"] == "Custom Carpentry"

    # Reject disallowed fields on create / patch
    assert (
        client.post(
            "/api/v1/customers/me/jobs",
            json={"title": "Bad", "customerId": str(uuid4()), "isPaid": True},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/customers/me/jobs/{job_id}",
            json={"unknownField": "x"},
        ).status_code
        == 422
    )

    # List customer jobs
    res_list = client.get("/api/v1/customers/me/jobs")
    assert res_list.status_code == 200
    assert len(res_list.json()["items"]) == 1

    # Get single customer job + shared job detail
    assert client.get(f"/api/v1/customers/me/jobs/{job_id}").status_code == 200
    assert client.get(f"/api/v1/jobs/{job_id}").status_code == 200

    # Patch job
    res_patch = client.patch(
        f"/api/v1/customers/me/jobs/{job_id}",
        json={"title": "Updated Carpentry", "price": "1500"},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["title"] == "Updated Carpentry"

    # Mark as paid
    res_pay = client.post(f"/api/v1/customers/me/jobs/{job_id}/pay")
    assert res_pay.status_code == 200
    assert res_pay.json()["is_paid"] is True

    # Close job
    res_close = client.post(f"/api/v1/customers/me/jobs/{job_id}/close")
    assert res_close.status_code == 200
    assert res_close.json()["status"] == "rejected"

    # Accept a provider bid
    provider_id = uuid4()
    res_accept = client.post(
        f"/api/v1/customers/me/jobs/{job_id}/accept-bid",
        json={"providerId": str(provider_id), "bidPrice": "1500"},
    )
    assert res_accept.status_code == 200
    assert res_accept.json()["accepted"] is True
    mock_customer_jobs_service.accept_bid.assert_awaited_once_with(
        job_id=job_id,
        customer_id=cust_id,
        provider_id=provider_id,
        bid_price="1500",
    )

    # Delete job
    res_del = client.delete(f"/api/v1/customers/me/jobs/{job_id}")
    assert res_del.status_code == 204


def test_provider_bidding_flow(api_client, mock_provider_jobs_service):
    user_id = uuid4()
    prov_id = uuid4()
    job_id = str(uuid4())

    mock_provider_jobs_service.list_open_jobs.return_value = [
        JobRequestDomain(id=job_id, title="Fix electrical panel", price="2000")
    ]
    mock_provider_jobs_service.list_my_bids.return_value = [
        JobRequestDomain(
            id=job_id,
            title="Fix electrical panel",
            bid_list=[{"providerId": str(prov_id), "bidPrice": "1800"}],
        )
    ]
    mock_provider_jobs_service.submit_bid.return_value = JobRequestDomain(
        id=job_id,
        title="Fix electrical panel",
        bid_list=[{"providerId": str(prov_id), "bidPrice": "1800"}],
    )

    ctx = AuthContext(
        user_id=user_id,
        email="provider@example.com",
        roles=["provider"],
        provider_id=prov_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_provider_jobs_service] = lambda: mock_provider_jobs_service

    # Open jobs list (provider-scoped)
    res_open = client.get("/api/v1/providers/me/jobs/open")
    assert res_open.status_code == 200
    assert len(res_open.json()["items"]) == 1

    # My bids list
    res_bids = client.get("/api/v1/providers/me/jobs/bids")
    assert res_bids.status_code == 200
    assert len(res_bids.json()["items"]) == 1

    # Invalid bidPrice rejected at schema boundary
    assert (
        client.post(
            f"/api/v1/providers/me/jobs/{job_id}/bid",
            json={"bidPrice": "0"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/providers/me/jobs/{job_id}/bid",
            json={"bidPrice": "abc"},
        ).status_code
        == 422
    )

    # Submit bid
    res_bid = client.post(
        f"/api/v1/providers/me/jobs/{job_id}/bid",
        json={"bidPrice": "1800", "message": "Can do it today"},
    )
    assert res_bid.status_code == 200
    assert len(res_bid.json()["bidList"]) == 1

    # Bidding on closed job maps to 400
    mock_provider_jobs_service.submit_bid.side_effect = JobRequestStateError("Closed")
    assert (
        client.post(
            f"/api/v1/providers/me/jobs/{job_id}/bid",
            json={"bidPrice": "1800"},
        ).status_code
        == 400
    )


def test_jobs_auth_role_and_openapi_tags(api_client, mock_shared_job_service):
    unauth = api_client()
    job_id = str(uuid4())
    assert unauth.get("/api/v1/customers/me/jobs").status_code == 401
    assert unauth.get("/api/v1/providers/me/jobs/open").status_code == 401
    assert unauth.get("/api/v1/providers/me/jobs/bids").status_code == 401
    assert unauth.get(f"/api/v1/jobs/{job_id}").status_code == 401

    cust_ctx = AuthContext(
        user_id=uuid4(),
        email="c@example.com",
        roles=["customer"],
        customer_id=uuid4(),
    )
    cust_client = api_client(auth_context=cust_ctx)
    # Restore real role-check dependencies so cross-role requests return 403
    cust_client.app.dependency_overrides.pop(require_provider_profile, None)
    cust_client.app.dependency_overrides.pop(require_customer_profile, None)
    assert cust_client.get("/api/v1/providers/me/jobs/open").status_code == 403
    assert cust_client.get("/api/v1/providers/me/jobs/bids").status_code == 403
    assert cust_client.post(f"/api/v1/providers/me/jobs/{job_id}/bid", json={"bidPrice": "10"}).status_code == 403

    prov_ctx = AuthContext(
        user_id=uuid4(),
        email="p@example.com",
        roles=["provider"],
        provider_id=uuid4(),
    )
    prov_client = api_client(auth_context=prov_ctx)
    prov_client.app.dependency_overrides.pop(require_provider_profile, None)
    prov_client.app.dependency_overrides.pop(require_customer_profile, None)
    assert prov_client.get("/api/v1/customers/me/jobs").status_code == 403
    assert prov_client.post("/api/v1/customers/me/jobs", json={"title": "Test"}).status_code == 403

    mock_shared_job_service.get_job_for_actor.side_effect = JobRequestPermissionError()
    cust_client.app.dependency_overrides[get_job_request_service] = lambda: mock_shared_job_service
    assert cust_client.get(f"/api/v1/jobs/{job_id}").status_code == 403

    schema = unauth.get("/openapi.json").json()
    tag_names = [t["name"] for t in schema.get("tags", [])]
    assert "Customer Jobs" in tag_names
    assert "Provider Jobs" in tag_names
    assert "Jobs" in tag_names
    assert schema["paths"]["/api/v1/customers/me/jobs"]["get"]["tags"] == ["Customer Jobs"]
    assert schema["paths"]["/api/v1/providers/me/jobs/open"]["get"]["tags"] == ["Provider Jobs"]
    assert schema["paths"]["/api/v1/jobs/{job_id}"]["get"]["tags"] == ["Jobs"]


def test_customer_service_offer_flow(
    api_client, mock_customer_offers_service, mock_offer_service
):
    user_id = uuid4()
    cust_id = uuid4()
    prov_id = uuid4()
    srv_id = uuid4()
    offer_id = uuid4()

    pending_offer = ServiceOfferDomain(
        id=offer_id,
        service_id=str(srv_id),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=650.0,
        status="pending",
    )
    mock_customer_offers_service.create_offer.return_value = pending_offer
    mock_customer_offers_service.list_offers.return_value = [pending_offer]
    mock_customer_offers_service.get_offer.return_value = pending_offer
    mock_offer_service.get_offer_for_actor.return_value = pending_offer

    ctx = AuthContext(
        user_id=user_id,
        email="customer@example.com",
        roles=["customer"],
        customer_id=cust_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_customer_offers_service] = (
        lambda: mock_customer_offers_service
    )
    client.app.dependency_overrides[get_service_offer_service] = lambda: mock_offer_service

    # Schema validation guards (offeredPrice <= 0, blank serviceDescription, extra field)
    assert (
        client.post(
            "/api/v1/customers/me/offers",
            json={
                "serviceId": str(srv_id),
                "providerId": str(prov_id),
                "offeredPrice": 0,
                "serviceDescription": "Valid",
                "bookingAddress": {"address": "CMC"},
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/customers/me/offers",
            json={
                "serviceId": str(srv_id),
                "providerId": str(prov_id),
                "offeredPrice": 650.0,
                "serviceDescription": "   ",
                "bookingAddress": {"address": "CMC"},
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/customers/me/offers",
            json={
                "serviceId": str(srv_id),
                "providerId": str(prov_id),
                "offeredPrice": 650.0,
                "serviceDescription": "Deep clean",
                "bookingAddress": {"address": "CMC"},
                "extraField": "nope",
            },
        ).status_code
        == 422
    )

    # Create offer
    payload = {
        "serviceId": str(srv_id),
        "providerId": str(prov_id),
        "offeredPrice": 650.0,
        "serviceDescription": "Deep clean whole apartment",
        "bookingAddress": {"address": "CMC, Addis Ababa"},
    }
    res_create = client.post("/api/v1/customers/me/offers", json=payload)
    assert res_create.status_code == 201
    assert res_create.json()["offeredPrice"] == 650.0

    # List customer offers
    res_list = client.get("/api/v1/customers/me/offers")
    assert res_list.status_code == 200
    assert len(res_list.json()["items"]) == 1

    # Get customer-scoped & shared offer
    assert client.get(f"/api/v1/customers/me/offers/{offer_id}").status_code == 200
    assert client.get(f"/api/v1/offers/{offer_id}").status_code == 200

    # Cancel offer
    mock_customer_offers_service.cancel_offer.return_value = ServiceOfferDomain(
        id=offer_id,
        service_id=str(srv_id),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=650.0,
        status="cancelled",
    )
    res_cancel = client.post(f"/api/v1/customers/me/offers/{offer_id}/cancel")
    assert res_cancel.status_code == 200
    assert res_cancel.json()["status"] == "cancelled"


def test_provider_offer_accept_and_attach_booking(
    api_client, mock_provider_offers_service, mock_offer_service
):
    user_id = uuid4()
    prov_id = uuid4()
    cust_id = uuid4()
    offer_id = uuid4()
    booking_id = uuid4()

    accepted_offer = ServiceOfferDomain(
        id=offer_id,
        service_id=str(uuid4()),
        customer_id=str(cust_id),
        provider_id=str(prov_id),
        offered_price=900.0,
        status="accepted",
        booking_id=str(booking_id),
    )
    mock_provider_offers_service.list_offers.return_value = [accepted_offer]
    mock_provider_offers_service.accept_and_book.return_value = BookingDomain(
        id=booking_id,
        provider_id=prov_id,
        customer_id=cust_id,
        service_name="Custom Offer Job",
        status="accepted",
    )
    mock_provider_offers_service.get_offer.return_value = accepted_offer
    mock_offer_service.get_by_booking_for_actor.return_value = accepted_offer

    ctx = AuthContext(
        user_id=user_id,
        email="provider@example.com",
        roles=["provider"],
        provider_id=prov_id,
    )
    client = api_client(auth_context=ctx)
    client.app.dependency_overrides[get_provider_offers_service] = (
        lambda: mock_provider_offers_service
    )
    client.app.dependency_overrides[get_service_offer_service] = lambda: mock_offer_service

    # List & get provider offers
    assert len(client.get("/api/v1/providers/me/offers").json()["items"]) == 1
    assert client.get(f"/api/v1/providers/me/offers/{offer_id}").status_code == 200

    # Accept offer
    res_accept = client.post(f"/api/v1/providers/me/offers/{offer_id}/accept")
    assert res_accept.status_code == 200
    assert res_accept.json()["status"] == "accepted"
    assert res_accept.json()["bookingId"] == str(booking_id)

    # Create booking from offer
    res_booking = client.post(f"/api/v1/providers/me/offers/{offer_id}/create-booking")
    assert res_booking.status_code == 200
    assert res_booking.json()["id"] == str(booking_id)

    # By-booking shared lookup
    res_by_bk = client.get(f"/api/v1/offers/by-booking/{booking_id}")
    assert res_by_bk.status_code == 200
    assert res_by_bk.json()["bookingId"] == str(booking_id)

    # Attach booking
    mock_offer_service.attach_booking.return_value = accepted_offer
    res_attach = client.post(
        f"/api/v1/offers/{offer_id}/attach-booking",
        json={"bookingId": str(booking_id)},
    )
    assert res_attach.status_code == 200
    assert res_attach.json()["bookingId"] == str(booking_id)


def test_offers_auth_role_and_openapi_tags(api_client, mock_offer_service):
    unauth = api_client()
    offer_id = uuid4()
    booking_id = uuid4()

    assert unauth.get("/api/v1/customers/me/offers").status_code == 401
    assert unauth.get("/api/v1/providers/me/offers").status_code == 401
    assert unauth.get(f"/api/v1/offers/{offer_id}").status_code == 401
    assert unauth.get(f"/api/v1/offers/by-booking/{booking_id}").status_code == 401

    cust_ctx = AuthContext(
        user_id=uuid4(),
        email="c@example.com",
        roles=["customer"],
        customer_id=uuid4(),
    )
    cust_client = api_client(auth_context=cust_ctx)
    cust_client.app.dependency_overrides.pop(require_provider_profile, None)
    cust_client.app.dependency_overrides.pop(require_customer_profile, None)
    assert cust_client.get("/api/v1/providers/me/offers").status_code == 403
    assert cust_client.post(f"/api/v1/providers/me/offers/{offer_id}/accept").status_code == 403

    prov_ctx = AuthContext(
        user_id=uuid4(),
        email="p@example.com",
        roles=["provider"],
        provider_id=uuid4(),
    )
    prov_client = api_client(auth_context=prov_ctx)
    prov_client.app.dependency_overrides.pop(require_provider_profile, None)
    prov_client.app.dependency_overrides.pop(require_customer_profile, None)
    assert prov_client.get("/api/v1/customers/me/offers").status_code == 403
    assert prov_client.post(f"/api/v1/customers/me/offers/{offer_id}/cancel").status_code == 403

    mock_offer_service.get_by_booking_for_actor.side_effect = ServiceOfferPermissionError()
    cust_client.app.dependency_overrides[get_service_offer_service] = lambda: mock_offer_service
    assert cust_client.get(f"/api/v1/offers/by-booking/{booking_id}").status_code == 403

    schema = unauth.get("/openapi.json").json()
    tag_names = [t["name"] for t in schema.get("tags", [])]
    assert "Customer Offers" in tag_names
    assert "Provider Offers" in tag_names
    assert "Offers" in tag_names
    assert schema["paths"]["/api/v1/customers/me/offers"]["get"]["tags"] == ["Customer Offers"]
    assert schema["paths"]["/api/v1/providers/me/offers"]["get"]["tags"] == ["Provider Offers"]
    assert schema["paths"]["/api/v1/offers/{offer_id}"]["get"]["tags"] == ["Offers"]

