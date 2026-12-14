"""Provider API routers."""

from fastapi import APIRouter

from app.api.v1.routers.provider.bookings import router as bookings_router
from app.api.v1.routers.provider.company import router as company_router
from app.api.v1.routers.provider.documents import router as documents_router
from app.api.v1.routers.provider.handymen import router as handymen_router
from app.api.v1.routers.provider.jobs import router as jobs_router
from app.api.v1.routers.provider.offers import router as offers_router
from app.api.v1.routers.provider.payment_methods import router as payment_methods_router
from app.api.v1.routers.provider.profile import router as profile_router
from app.api.v1.routers.provider.services import router as services_router

router = APIRouter()
router.include_router(profile_router)
router.include_router(company_router)
router.include_router(documents_router)
router.include_router(services_router)
router.include_router(bookings_router)
router.include_router(jobs_router)
router.include_router(offers_router)
router.include_router(handymen_router)
router.include_router(payment_methods_router)

__all__ = [
    "bookings_router",
    "company_router",
    "documents_router",
    "handymen_router",
    "jobs_router",
    "offers_router",
    "payment_methods_router",
    "profile_router",
    "router",
    "services_router",
]
