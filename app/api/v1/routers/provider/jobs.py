"""Provider open job discovery and bidding endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.v1.routers.provider.deps import get_provider_jobs_service
from app.api.v1.schemas.common import Page, PageMeta
from app.api.v1.schemas.provider.jobs import JobBidCreate, JobRequestOut
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderJobsService

router = APIRouter(prefix="/providers", tags=["Provider Jobs"])


@router.get(
    "/me/jobs/open",
    response_model=Page[JobRequestOut],
    operation_id="providers_list_open_jobs",
    summary="List open customer job requests available for providers to bid on",
)
async def list_open_jobs(
    ctx: RequireProvider,
    service: Annotated[ProviderJobsService, Depends(get_provider_jobs_service)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[JobRequestOut]:
    assert ctx.provider_id is not None
    rows = await service.list_open_jobs(limit=limit, offset=offset)
    return Page(
        items=[JobRequestOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.get(
    "/me/jobs/bids",
    response_model=Page[JobRequestOut],
    operation_id="providers_list_job_bids",
    summary="List job requests containing bids from the authenticated provider",
)
async def list_my_bids(
    ctx: RequireProvider,
    service: Annotated[ProviderJobsService, Depends(get_provider_jobs_service)],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[JobRequestOut]:
    assert ctx.provider_id is not None
    rows = await service.list_my_bids(ctx.provider_id, limit=limit, offset=offset)
    return Page(
        items=[JobRequestOut.model_validate(r) for r in rows],
        meta=PageMeta(limit=limit, offset=offset),
    )


@router.post(
    "/me/jobs/{job_id}/bid",
    response_model=JobRequestOut,
    operation_id="providers_bid_on_job",
    summary="Submit or update a provider bid on an open job request",
)
async def bid_on_job(
    job_id: str,
    body: JobBidCreate,
    ctx: RequireProvider,
    service: Annotated[ProviderJobsService, Depends(get_provider_jobs_service)],
) -> JobRequestOut:
    assert ctx.provider_id is not None
    updated = await service.submit_bid(
        job_id=job_id,
        provider_id=ctx.provider_id,
        bid_data=body.model_dump(exclude_unset=True),
    )
    return JobRequestOut.model_validate(updated)
