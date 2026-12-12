"""Provider-facing service for discovering open jobs and placing bids."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from app.domain.crm import JobRequestDomain
from app.domain.exceptions.job import (
    JobRequestNotFoundError,
    JobRequestStateError,
    JobRequestValidationError,
)
from app.persistence.repositories.job_request_repo import JobRequestRepository


class ProviderJobsService:
    """Service managing open job discovery and provider bidding."""

    def __init__(self, job_repo: JobRequestRepository) -> None:
        self.job_repo = job_repo

    async def list_open_jobs(
        self, *, limit: int = 50, offset: int = 0
    ) -> list[JobRequestDomain]:
        return await self.job_repo.list_open_jobs(limit=limit, offset=offset)

    async def list_my_bids(
        self, provider_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[JobRequestDomain]:
        return await self.job_repo.list_provider_bids(
            provider_id, limit=limit, offset=offset
        )

    async def submit_bid(
        self,
        job_id: str,
        provider_id: UUID,
        bid_data: dict[str, Any],
    ) -> JobRequestDomain:
        job = await self.job_repo.get_by_id(job_id)
        if not job:
            raise JobRequestNotFoundError(job_id)

        if job.accepted is True or job.status == "rejected":
            raise JobRequestStateError("Cannot bid on a closed or accepted job request.")

        raw_price = str(bid_data.get("bid_price") or bid_data.get("bidPrice") or "").strip()
        if not raw_price:
            raise JobRequestValidationError("Bid price must be a positive number.")
        try:
            parsed_price = Decimal(raw_price)
        except InvalidOperation as exc:
            raise JobRequestValidationError("Bid price must be a valid number.") from exc
        if not parsed_price.is_finite() or parsed_price <= 0:
            raise JobRequestValidationError("Bid price must be greater than zero.")

        now = datetime.now(timezone.utc)
        bid = {
            "providerId": str(provider_id),
            "bidPrice": raw_price,
            "message": bid_data.get("message"),
            "note": bid_data.get("note"),
            "createdAt": now.isoformat(),
        }
        updated = await self.job_repo.add_bid(job_id, bid)
        if not updated:
            raise JobRequestNotFoundError(job_id)
        return updated
