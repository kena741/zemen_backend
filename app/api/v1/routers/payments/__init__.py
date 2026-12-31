"""Payment routes grouped into configurations, booking payments, service tiers, and wallet."""

from fastapi import APIRouter

from app.api.v1.routers.payments.bookings import router as bookings_router
from app.api.v1.routers.payments.config import router as config_router
from app.api.v1.routers.payments.deps import (
    get_chapa_payment_service,
    get_telebirr_payment_service,
)
from app.api.v1.routers.payments.service_tier import router as service_tier_router
from app.api.v1.routers.payments.wallet import router as wallet_router

router = APIRouter(prefix="/payments")
router.include_router(config_router)
router.include_router(bookings_router)
router.include_router(service_tier_router)
router.include_router(wallet_router)

__all__ = [
    "bookings_router",
    "config_router",
    "get_chapa_payment_service",
    "get_telebirr_payment_service",
    "router",
    "service_tier_router",
    "wallet_router",
]
