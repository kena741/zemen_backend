"""Admin dashboard analytics API."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.admin_deps import AdminContext, require_admin_permission
from app.core.services.admin.dashboard_service import DashboardAdminService
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-dashboard"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadFinance = Annotated[AdminContext, Depends(require_admin_permission("finance:read"))]


@router.get(
    "/dashboard/analytics",
    operation_id="admin_dashboard_analytics",
    summary="Dashboard revenue analytics for admin home",
)
async def dashboard_analytics(
    _: CanReadFinance,
    db: Db,
    range: Literal["today", "7d", "30d", "all"] = Query(default="30d"),
) -> dict[str, Any]:
    service = DashboardAdminService(db)
    data = await service.analytics(range_key=range)
    return {"data": data}
