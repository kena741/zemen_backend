from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.exception_handler import register_exception_handlers
from app.config import settings, EnvironmentOptions
from app.persistence.sqlalchemy.map_registry import init_mapper


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Automatic Telegram Webhook Registration on application startup
    if (
        settings.TELEGRAM_AUTO_REGISTER_WEBHOOK
        and settings.TELEGRAM_BOT_TOKEN
        and settings.TELEGRAM_WEBHOOK_URL
    ):
        from app.core.services.telegram_service import register_webhook

        await register_webhook()

    yield


def register_router(app: FastAPI) -> FastAPI:
    from app.api.v1 import api_v1_router
    from app.api.v1.routers.auth import sms_compat_router

    app.include_router(api_v1_router)
    app.include_router(sms_compat_router)
    return app


def create_app() -> FastAPI:
    env_name = EnvironmentOptions(settings.ENVIRONMENT).name
    app = FastAPI(
        title=f"Zemen Service API — {env_name}",
        version="0.1.0",
        lifespan=lifespan,
        swagger_ui_parameters={"docExpansion": "none"},
        description=(
            "Dedicated backend for Zemen Service (customer + provider). "
            "Validates existing Supabase Auth JWTs and uses the shared betegna Postgres schema. "
            "Released mobile clients may continue using PostgREST during migration."
        ),
        openapi_tags=[
            {"name": "Health", "description": "Liveness / readiness"},
            {"name": "Auth", "description": "Session introspection (Supabase JWT)"},
            {"name": "Catalog", "description": "Categories, sub-categories, public services"},
            {"name": "Config", "description": "Banners, taxes, coupons, app/mobile settings"},
            {"name": "Customer Profile", "description": "Customer profile and public lookup"},
            {"name": "Customer Jobs", "description": "Customer custom job requests lifecycle"},
            {"name": "Customer Offers", "description": "Customer custom service offers lifecycle"},
            {"name": "Customers", "description": "Customer saved service details"},
            {"name": "Provider Profile", "description": "Provider profile and public lookup"},
            {"name": "Provider Company", "description": "Provider company profile"},
            {"name": "Provider Documents", "description": "Provider verification documents, deliveries, and requests"},
            {"name": "Provider Services", "description": "Provider service offerings management"},
            {"name": "Provider Bookings", "description": "Provider booking lifecycle and monthly earnings"},
            {"name": "Provider Jobs", "description": "Provider open job discovery and bidding"},
            {"name": "Provider Offers", "description": "Provider custom service offer review and booking creation"},
            {"name": "Provider Handymen", "description": "Provider handyman personnel management"},
            {"name": "Provider Payment Methods", "description": "Provider payout bank and payment methods"},
            {"name": "Bookings", "description": "booked_service reads / later lifecycle actions"},
            {"name": "Jobs", "description": "Shared job request detail lookup"},
            {"name": "Offers", "description": "Shared service offer lookup and booking linkage"},
            {"name": "Reviews", "description": "review_customer reads"},
            {"name": "Notifications", "description": "notification inbox"},
            {"name": "Telegram", "description": "Telegram bot webhook and invite tracking"},
            {"name": "Wallet", "description": "Wallet balances, ledger transactions, withdrawals, and payout methods"},
            {"name": "Payment Configurations", "description": "Payment gateway settings, platform taxes, supported banks, and readiness"},
            {"name": "Booking Payments", "description": "Booking gateway checkout, verification, completion payouts, and refunds"},
            {"name": "Service Tier Payments", "description": "Provider subscription plans, tier upgrades, activation, and featured service payments"},
            {"name": "Wallet Payments", "description": "Wallet top-up verification and fulfillment"},
            {"name": "Admin", "description": "lolelink-admin: admin-role checks + admin_activity_log on every write"},
        ],
    )

    init_mapper()
    register_router(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    return register_exception_handlers(app)


__all__ = ["create_app"]
