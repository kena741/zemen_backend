"""Shared service for authenticated job request detail lookup."""

from __future__ import annotations

from uuid import UUID

from app.domain.crm import JobRequestDomain
from app.domain.exceptions.job import (
    JobRequestNotFoundError,
    JobRequestPermissionError,
)
from app.persistence.repositories.job_request_repo import JobRequestRepository


class JobRequestService:
    """Shared read service enforcing actor access to job request details."""

    def __init__(self, job_repo: JobRequestRepository) -> None:
        self.job_repo = job_repo

    async def get_job_for_actor(
        self,
        job_id: str,
        *,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
    ) -> JobRequestDomain:
        job = await self.job_repo.get_by_id_enriched(job_id)
        if not job:
            raise JobRequestNotFoundError(job_id)

        if "admin" in roles:
            return job

        if customer_id is not None and job.customer_id == customer_id:
            return job

        if provider_id is not None:
            is_open = (job.accepted is not True) and (job.status != "rejected")
            has_bid = any(
                isinstance(b, dict)
                and str(b.get("providerId") or b.get("provider_id")) == str(provider_id)
                for b in (job.bid_list or [])
            )
            if is_open or job.provider_id == provider_id or has_bid:
                return job

        raise JobRequestPermissionError("You do not have access to this job request.")
