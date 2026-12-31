"""Request schemas for CRM and Customer Job Requests."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateJobRequestPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    customer_id: UUID = Field(alias="customerId")
    category_id: str | None = Field(default=None, alias="categoryId")
    sub_category_id: UUID | None = Field(default=None, alias="subCategoryId")
    title: str = Field(min_length=1)
    description: str | None = None
    price: str | None = None
    open_for_bidding: bool = Field(default=True, alias="openForBidding")


class UpdateJobRequestPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str | None = None
    action: Literal["accept", "reject", "pending"] | None = None
    title: str | None = None
    description: str | None = None
    price: str | None = None


class DeleteJobRequestPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str | None = None
    customer_id: UUID | None = Field(default=None, alias="customerId")

