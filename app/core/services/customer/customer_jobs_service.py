"""Customer-facing service for managing custom job requests."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID, uuid4

from app.domain.crm import JobRequestDomain
from app.domain.exceptions.job import (
    JobRequestNotFoundError,
    JobRequestPermissionError,
    JobRequestStateError,
    JobRequestValidationError,
)
from app.persistence.repositories.job_request_repo import JobRequestRepository


class CustomerJobsService:
    """Service managing a customer's custom job listings."""

    def __init__(self, job_repo: JobRequestRepository) -> None:
        self.job_repo = job_repo

    async def list_jobs(
        self, customer_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[JobRequestDomain]:
        return await self.job_repo.list_for_customer(customer_id, limit=limit, offset=offset)

    async def _require_owned_job(self, job_id: str, customer_id: UUID) -> JobRequestDomain:
        job = await self.job_repo.get_by_id(job_id)
        if not job:
            raise JobRequestNotFoundError(job_id)
        if job.customer_id != customer_id:
            raise JobRequestPermissionError("You do not own this job request.")
        return job

    async def get_job(self, job_id: str, customer_id: UUID) -> JobRequestDomain:
        job = await self.job_repo.get_by_id_enriched(job_id)
        if not job:
            raise JobRequestNotFoundError(job_id)
        if job.customer_id != customer_id:
            raise JobRequestPermissionError("You do not own this job request.")
        return job

    async def create_job(self, customer_id: UUID, payload: dict[str, Any]) -> JobRequestDomain:
        title = payload.get("title")
        description = payload.get("description")
        clean_title = title.strip() if isinstance(title, str) else title
        clean_desc = description.strip() if isinstance(description, str) else description
        if not clean_title and not clean_desc:
            raise JobRequestValidationError("Job request must include a title or description.")

        data = dict(payload)
        data["id"] = str(uuid4())
        data["customer_id"] = customer_id
        data["provider_id"] = None
        data["accepted"] = False
        data["is_paid"] = False
        data["bid_list"] = []
        if clean_title is not None:
            data["title"] = clean_title
        if clean_desc is not None:
            data["description"] = clean_desc
        return await self.job_repo.create_job(data)

    async def update_job(
        self, job_id: str, customer_id: UUID, patch: dict[str, Any]
    ) -> JobRequestDomain:
        existing = await self._require_owned_job(job_id, customer_id)
        if existing.status == "rejected":
            raise JobRequestStateError("Cannot update a closed job request.")

        clean_patch = {k: v for k, v in patch.items() if v is not None}
        if "title" in clean_patch and isinstance(clean_patch["title"], str):
            clean_patch["title"] = clean_patch["title"].strip()
        if "description" in clean_patch and isinstance(clean_patch["description"], str):
            clean_patch["description"] = clean_patch["description"].strip()

        next_title = clean_patch.get("title", existing.title)
        next_desc = clean_patch.get("description", existing.description)
        if not next_title and not next_desc:
            raise JobRequestValidationError("Job request must include a title or description.")

        if not clean_patch:
            return existing

        updated = await self.job_repo.update_job_fields(job_id, clean_patch)
        if not updated:
            raise JobRequestNotFoundError(job_id)
        return updated

    async def close_job(self, job_id: str, customer_id: UUID) -> JobRequestDomain:
        existing = await self._require_owned_job(job_id, customer_id)
        if existing.status == "rejected" and existing.accepted is False:
            raise JobRequestStateError("Job request is already closed.")

        closed = await self.job_repo.close_job(job_id)
        if not closed:
            raise JobRequestNotFoundError(job_id)
        return closed

    async def accept_bid(
        self,
        job_id: str,
        customer_id: UUID,
        provider_id: UUID,
        bid_price: str,
    ) -> JobRequestDomain:
        existing = await self._require_owned_job(job_id, customer_id)
        if existing.accepted is True or existing.status == "rejected":
            raise JobRequestStateError("Cannot accept a bid on a closed job request.")

        try:
            requested_price = Decimal(bid_price)
        except InvalidOperation as exc:
            raise JobRequestValidationError("Bid price must be a valid number.") from exc

        provider_id_text = str(provider_id)
        matched = False
        for bid in existing.bid_list or []:
            if not isinstance(bid, dict):
                continue
            bid_provider = str(bid.get("providerId") or bid.get("provider_id") or "")
            raw_price = bid.get("bidPrice") or bid.get("bid_price") or bid.get("price")
            if bid_provider != provider_id_text or raw_price is None:
                continue
            try:
                matched = Decimal(str(raw_price)) == requested_price
            except InvalidOperation:
                matched = False
            if matched:
                break

        if not matched:
            raise JobRequestValidationError("The selected bid no longer exists.")

        updated = await self.job_repo.update_job_fields(
            job_id,
            {
                "accepted": True,
                "status": "accepted",
                "provider_id": provider_id,
                "bid_price": bid_price,
            },
        )
        if not updated:
            raise JobRequestNotFoundError(job_id)
        return updated

    async def mark_as_paid(self, job_id: str, customer_id: UUID) -> bool:
        await self._require_owned_job(job_id, customer_id)
        marked = await self.job_repo.mark_as_paid(job_id)
        if not marked:
            raise JobRequestNotFoundError(job_id)
        return True

    async def delete_job(self, job_id: str, customer_id: UUID) -> bool:
        await self._require_owned_job(job_id, customer_id)
        deleted = await self.job_repo.delete_job_by_customer(job_id, customer_id)
        if not deleted:
            raise JobRequestNotFoundError(job_id)
        return True
