"""Customer API routers."""

from fastapi import APIRouter

from app.api.v1.routers.customer.bookings import router as bookings_router
from app.api.v1.routers.customer.documents import router as documents_router
from app.api.v1.routers.customer.jobs import router as jobs_router
from app.api.v1.routers.customer.offers import router as offers_router
from app.api.v1.routers.customer.profile import router as profile_router
from app.api.v1.routers.customer.saved_services import router as saved_services_router

router = APIRouter()
router.include_router(bookings_router)
router.include_router(documents_router)
router.include_router(jobs_router)
router.include_router(offers_router)
router.include_router(saved_services_router)
router.include_router(profile_router)

__all__ = [
    "bookings_router",
    "documents_router",
    "jobs_router",
    "offers_router",
    "profile_router",
    "router",
    "saved_services_router",
]
