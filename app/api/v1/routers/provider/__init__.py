"""Provider API routers."""

from fastapi import APIRouter

from app.api.v1.routers.provider.company import router as company_router
from app.api.v1.routers.provider.documents import router as documents_router
from app.api.v1.routers.provider.profile import router as profile_router

router = APIRouter(prefix="/providers")
router.include_router(profile_router)
router.include_router(company_router)
router.include_router(documents_router)

__all__ = ["company_router", "documents_router", "profile_router", "router"]
