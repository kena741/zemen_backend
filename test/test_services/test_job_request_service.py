"""Unit tests for CustomerJobsService, ProviderJobsService, and shared JobRequestService."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.customer import CustomerJobsService
from app.core.services.job_request_service import JobRequestService
from app.core.services.provider import ProviderJobsService
from app.domain.crm import JobRequestDomain
from app.domain.exceptions import (
    JobRequestNotFoundError,
    JobRequestPermissionError,
    JobRequestStateError,
    JobRequestValidationError,
)


@pytest.fixture
def mock_job_repo():
    return AsyncMock()


@pytest.fixture
def customer_jobs_service(mock_job_repo):
    return CustomerJobsService(job_repo=mock_job_repo)


@pytest.fixture
def provider_jobs_service(mock_job_repo):
    return ProviderJobsService(job_repo=mock_job_repo)


@pytest.fixture
def shared_jobs_service(mock_job_repo):
    return JobRequestService(job_repo=mock_job_repo)


# ======================== CustomerJobsService ========================


@pytest.mark.asyncio
async def test_customer_create_job_success(customer_jobs_service, mock_job_repo):
    cust_id = uuid4()
    job = JobRequestDomain(
        id=str(uuid4()),
        customer_id=cust_id,
        title="Fix broken roof tile",
        description="Water leaking during heavy rain",
        price="1500",
    )
    mock_job_repo.create_job.return_value = job

    created = await customer_jobs_service.create_job(
        customer_id=cust_id,
        payload={"title": " Fix broken roof tile ", "description": "Water leaking", "price": "1500"},
    )
    assert created.title == "Fix broken roof tile"
    mock_job_repo.create_job.assert_awaited_once()
    sent_payload = mock_job_repo.create_job.call_args.args[0]
    assert sent_payload["customer_id"] == cust_id
    assert sent_payload["is_paid"] is False
    assert sent_payload["accepted"] is False
    assert sent_payload["provider_id"] is None


@pytest.mark.asyncio
async def test_customer_create_job_validation_error(customer_jobs_service):
    with pytest.raises(JobRequestValidationError, match="must include a title or description"):
        await customer_jobs_service.create_job(
            customer_id=uuid4(),
            payload={"title": "   ", "price": "100"},
        )


@pytest.mark.asyncio
async def test_customer_update_and_close_ownership_and_state(customer_jobs_service, mock_job_repo):
    owner_id = uuid4()
    other_id = uuid4()
    job_id = str(uuid4())

    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id, customer_id=owner_id, title="Paint wall", status="accepted", accepted=False
    )

    with pytest.raises(JobRequestPermissionError):
        await customer_jobs_service.update_job(job_id, other_id, {"title": "Hijack"})

    with pytest.raises(JobRequestPermissionError):
        await customer_jobs_service.close_job(job_id, other_id)

    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id, customer_id=owner_id, title="Paint wall", status="rejected", accepted=False
    )
    with pytest.raises(JobRequestStateError):
        await customer_jobs_service.update_job(job_id, owner_id, {"title": "Edit closed"})
    with pytest.raises(JobRequestStateError):
        await customer_jobs_service.close_job(job_id, owner_id)


@pytest.mark.asyncio
async def test_customer_delete_job_success_and_errors(customer_jobs_service, mock_job_repo):
    job_id = str(uuid4())
    cust_id = uuid4()
    mock_job_repo.get_by_id.return_value = JobRequestDomain(id=job_id, customer_id=cust_id)
    mock_job_repo.delete_job_by_customer.return_value = True

    assert await customer_jobs_service.delete_job(job_id, cust_id) is True

    mock_job_repo.get_by_id.return_value = None
    with pytest.raises(JobRequestNotFoundError):
        await customer_jobs_service.delete_job(job_id, cust_id)


@pytest.mark.asyncio
async def test_customer_accept_bid_success_and_guards(customer_jobs_service, mock_job_repo):
    job_id = str(uuid4())
    cust_id = uuid4()
    prov_id = uuid4()
    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        status="accepted",
        accepted=False,
        bid_list=[{"providerId": str(prov_id), "bidPrice": "1500"}],
    )
    mock_job_repo.update_job_fields.return_value = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        provider_id=prov_id,
        status="accepted",
        accepted=True,
        bid_price="1500",
    )

    accepted = await customer_jobs_service.accept_bid(
        job_id,
        cust_id,
        prov_id,
        "1500",
    )
    assert accepted.accepted is True
    assert accepted.provider_id == prov_id
    mock_job_repo.update_job_fields.assert_awaited_once_with(
        job_id,
        {
            "accepted": True,
            "status": "accepted",
            "provider_id": prov_id,
            "bid_price": "1500",
        },
    )

    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id,
        customer_id=cust_id,
        status="accepted",
        accepted=False,
        bid_list=[{"providerId": str(uuid4()), "bidPrice": "1500"}],
    )
    with pytest.raises(JobRequestValidationError):
        await customer_jobs_service.accept_bid(job_id, cust_id, prov_id, "1500")


# ======================== ProviderJobsService ========================


@pytest.mark.asyncio
async def test_provider_submit_bid_success(provider_jobs_service, mock_job_repo):
    job_id = str(uuid4())
    prov_id = uuid4()
    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id, title="Paint walls", status="accepted", accepted=False
    )
    mock_job_repo.add_bid.return_value = JobRequestDomain(
        id=job_id,
        title="Paint walls",
        bid_list=[{"providerId": str(prov_id), "bidPrice": "2000"}],
    )

    res = await provider_jobs_service.submit_bid(
        job_id=job_id,
        provider_id=prov_id,
        bid_data={"bid_price": "2000", "message": "Can finish in 2 days"},
    )
    assert len(res.bid_list) == 1
    mock_job_repo.add_bid.assert_awaited_once()


@pytest.mark.asyncio
async def test_provider_submit_bid_guards(provider_jobs_service, mock_job_repo):
    job_id = str(uuid4())
    prov_id = uuid4()

    mock_job_repo.get_by_id.return_value = None
    with pytest.raises(JobRequestNotFoundError):
        await provider_jobs_service.submit_bid(job_id, prov_id, {"bidPrice": "100"})

    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id, title="Closed job", status="rejected", accepted=False
    )
    with pytest.raises(JobRequestStateError):
        await provider_jobs_service.submit_bid(job_id, prov_id, {"bidPrice": "100"})

    mock_job_repo.get_by_id.return_value = JobRequestDomain(
        id=job_id, title="Open job", status="accepted", accepted=False
    )
    with pytest.raises(JobRequestValidationError):
        await provider_jobs_service.submit_bid(job_id, prov_id, {"bidPrice": "-10"})


# ======================== Shared JobRequestService ========================


@pytest.mark.asyncio
async def test_shared_get_job_for_actor_access_control(shared_jobs_service, mock_job_repo):
    job_id = str(uuid4())
    owner_id = uuid4()
    other_cust_id = uuid4()
    prov_id = uuid4()

    closed_job = JobRequestDomain(
        id=job_id,
        customer_id=owner_id,
        status="rejected",
        accepted=False,
        bid_list=[{"providerId": str(prov_id), "bidPrice": "500"}],
    )
    mock_job_repo.get_by_id_enriched.return_value = closed_job

    assert (await shared_jobs_service.get_job_for_actor(job_id, roles=["admin"])).id == job_id
    assert (
        await shared_jobs_service.get_job_for_actor(job_id, roles=["customer"], customer_id=owner_id)
    ).id == job_id
    assert (
        await shared_jobs_service.get_job_for_actor(job_id, roles=["provider"], provider_id=prov_id)
    ).id == job_id

    with pytest.raises(JobRequestPermissionError):
        await shared_jobs_service.get_job_for_actor(job_id, roles=["customer"], customer_id=other_cust_id)

    with pytest.raises(JobRequestPermissionError):
        await shared_jobs_service.get_job_for_actor(job_id, roles=["provider"], provider_id=uuid4())
