"""Response schemas for Admin Users management."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class UserSmsDispatchResult(BaseModel):
    sent: bool
    recipient: str | None = None
    error: str | None = None


class SendTemporaryPasswordResponse(BaseModel):
    ok: bool = True
    user_id: UUID = Field(serialization_alias="userId")
    temporary_password: str = Field(serialization_alias="temporaryPassword")
    sms: UserSmsDispatchResult
