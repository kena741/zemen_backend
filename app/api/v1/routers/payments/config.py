"""Payment gateway configuration, taxes, supported banks, and readiness endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.api.v1.routers.payments.deps import get_chapa_payment_service
from app.api.v1.schemas.payments import BankOut, CountryTaxOut, PaymentSettingsOut
from app.config import settings
from app.core.services.chapa_payment_service import ChapaPaymentService

router = APIRouter(tags=["Payment Configurations"])


@router.get(
    "/settings",
    response_model=PaymentSettingsOut,
    summary="Get mobile payment gateway settings and public keys",
)
async def get_payment_settings(
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> PaymentSettingsOut:
    cfg = await service.get_payment_settings()
    return PaymentSettingsOut.model_validate(cfg)


@router.get(
    "/taxes",
    response_model=list[CountryTaxOut],
    summary="List active platform taxes and charges",
)
async def list_taxes(
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> list[CountryTaxOut]:
    taxes = await service.list_taxes()
    return [CountryTaxOut.model_validate(t) for t in taxes]


@router.get(
    "/chapa/banks",
    response_model=list[BankOut],
    summary="List Ethiopian banks supported by Chapa for payouts and transfers",
)
async def list_chapa_banks(
    service: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
    refresh: bool = Query(
        default=False,
        description="Force refresh the cached banks list from Chapa API",
    ),
) -> list[BankOut]:
    banks = await service.list_supported_banks(force_refresh=refresh)
    return [BankOut.model_validate(b) for b in banks]


@router.get(
    "/status",
    summary="Payment migration status",
)
async def payments_migration_status() -> dict[str, Any]:
    return {
        "enabled": settings.PAYMENTS_WRITES_ENABLED,
        "phase": 6,
        "chapaConfigured": bool((settings.CHAPA_SECRET_KEY or "").strip()),
        "telebirrConfigured": bool(
            (settings.TELEBIRR_FABRIC_APP_ID or "").strip()
            and (settings.TELEBIRR_APP_SECRET or "").strip()
            and (settings.TELEBIRR_PRIVATE_KEY or "").strip()
        ),
    }
