"""Customer custom job requests endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.customer.deps import get_customer_jobs_service
from app.api.v1.schemas.common import Page, PageMeta
from app.api.v1.schemas.customer.jobs import (
    CustomerJobAcceptBid,
    CustomerJobCreate,
    CustomerJobPatch,
    JobRequestOut,
)
from app.core.security.deps import RequireCustomer
from app.core.services.customer import CustomerJobsService

router = APIRouter(prefix="/customers", tags=["Customer Jobs"])


@router.get(
    "/me/jobs",
    response_model=Page[JobRequestOut],
    operation_id="customers_list_jobs",
    summary="List custom job requests created by the authenticated customer",
)
async def list_my_jobs(
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[JobRequestOut]:
    assert ctx.customer_id is not None
    rows = await service.list_jobs(ctx.customer_id, limit=limit, offset=offset)
    return Page(
        items=[JobRequestOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "/me/jobs",
    response_model=JobRequestOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="customers_create_job",
    summary="Create a custom job request for the authenticated customer",
)
async def create_my_job(
    body: CustomerJobCreate,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> JobRequestOut:
    assert ctx.customer_id is not None
    created = await service.create_job(
        customer_id=ctx.customer_id,
        payload=body.model_dump(exclude_unset=True),
    )
    return JobRequestOut.model_validate(created)


@router.get(
    "/me/jobs/{job_id}",
    response_model=JobRequestOut,
    operation_id="customers_get_job",
    summary="Get a single job request owned by the authenticated customer",
)
async def get_my_job(
    job_id: str,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> JobRequestOut:
    assert ctx.customer_id is not None
    item = await service.get_job(job_id=job_id, customer_id=ctx.customer_id)
    return JobRequestOut.model_validate(item)


@router.patch(
    "/me/jobs/{job_id}",
    response_model=JobRequestOut,
    operation_id="customers_update_job",
    summary="Update listing fields on a job request owned by the customer",
)
async def update_my_job(
    job_id: str,
    body: CustomerJobPatch,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> JobRequestOut:
    assert ctx.customer_id is not None
    updated = await service.update_job(
        job_id=job_id,
        customer_id=ctx.customer_id,
        patch=body.model_dump(exclude_unset=True),
    )
    return JobRequestOut.model_validate(updated)


@router.post(
    "/me/jobs/{job_id}/close",
    response_model=JobRequestOut,
    operation_id="customers_close_job",
    summary="Close a job request owned by the authenticated customer",
)
async def close_my_job(
    job_id: str,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> JobRequestOut:
    assert ctx.customer_id is not None
    closed = await service.close_job(job_id=job_id, customer_id=ctx.customer_id)
    return JobRequestOut.model_validate(closed)


@router.post(
    "/me/jobs/{job_id}/accept-bid",
    response_model=JobRequestOut,
    operation_id="customers_accept_job_bid",
    summary="Accept a provider bid on a customer-owned job request",
)
async def accept_my_job_bid(
    job_id: str,
    body: CustomerJobAcceptBid,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> JobRequestOut:
    assert ctx.customer_id is not None
    accepted = await service.accept_bid(
        job_id=job_id,
        customer_id=ctx.customer_id,
        provider_id=body.provider_id,
        bid_price=body.bid_price,
    )
    return JobRequestOut.model_validate(accepted)


@router.post(
    "/me/jobs/{job_id}/pay",
    operation_id="customers_pay_job",
    summary="Mark a customer job request as paid",
)
async def mark_my_job_paid(
    job_id: str,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> dict[str, Any]:
    assert ctx.customer_id is not None
    await service.mark_as_paid(job_id=job_id, customer_id=ctx.customer_id)
    return {"status": "ok", "job_id": job_id, "is_paid": True}


@router.delete(
    "/me/jobs/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="customers_delete_job",
    summary="Delete a job request owned by the authenticated customer",
)
async def delete_my_job(
    job_id: str,
    ctx: RequireCustomer,
    service: Annotated[CustomerJobsService, Depends(get_customer_jobs_service)],
) -> None:
    assert ctx.customer_id is not None
    await service.delete_job(job_id=job_id, customer_id=ctx.customer_id)
