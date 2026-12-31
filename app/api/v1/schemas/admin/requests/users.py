"""Request schemas for Admin Users management."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SendTemporaryPasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    password: str | None = Field(default=None, min_length=6)
