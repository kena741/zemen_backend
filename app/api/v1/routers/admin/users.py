"""Admin User Account endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.admin.requests.users import SendTemporaryPasswordRequest
from app.api.v1.schemas.admin.responses.users import (
    SendTemporaryPasswordResponse,
    UserSmsDispatchResult,
)
from app.core.security.admin_deps import AdminContext, require_any_admin_permission
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.user_account_service import AdminUserAccountService
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
from app.persistence.repositories.auth_repo import AuthRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-users"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanManageUserPasswords = Annotated[
    AdminContext,
    Depends(require_any_admin_permission("customers:write", "providers:write", "admins:write")),
]


def _get_user_account_service(db: AsyncSession) -> AdminUserAccountService:
    return AdminUserAccountService(
        auth_repo=AuthRepository(db),
        audit_service=AdminAuditService(ActivityLogRepository(db)),
    )


@router.post(
    "/users/{user_id}/send-temporary-password",
    response_model=SendTemporaryPasswordResponse,
    operation_id="admin_users_send_temporary_password",
    summary="Create a new temporary password for a user and send it via SMS",
)
async def send_temporary_password(
    user_id: UUID,
    ctx: CanManageUserPasswords,
    db: Db,
    body: SendTemporaryPasswordRequest | None = None,
) -> SendTemporaryPasswordResponse:
    service = _get_user_account_service(db)
    res = await service.send_temporary_password(
        user_id=user_id,
        password=body.password if body else None,
        ctx=ctx,
    )
    return SendTemporaryPasswordResponse(
        ok=res["ok"],
        user_id=res["user_id"],
        temporary_password=res["temporary_password"],
        sms=UserSmsDispatchResult.model_validate(res["sms"]),
    )
