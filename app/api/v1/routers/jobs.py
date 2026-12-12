"""Shared authenticated job request detail lookup router."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.job import JobRequestOut
from app.core.security.deps import RequireAuth
from app.core.services.job_request_service import JobRequestService
from app.persistence.repositories.job_request_repo import JobRequestRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def get_job_request_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JobRequestService:
    return JobRequestService(job_repo=JobRequestRepository(db))


@router.get(
    "/{job_id}",
    response_model=JobRequestOut,
    operation_id="jobs_get_by_id",
    summary="Get single job request detail if accessible to the authenticated customer or provider",
)
async def get_job(
    job_id: str,
    ctx: RequireAuth,
    service: Annotated[JobRequestService, Depends(get_job_request_service)],
) -> JobRequestOut:
    item = await service.get_job_for_actor(
        job_id,
        roles=list(ctx.roles),
        customer_id=ctx.customer_id,
        provider_id=ctx.provider_id,
    )
    return JobRequestOut.model_validate(item)
