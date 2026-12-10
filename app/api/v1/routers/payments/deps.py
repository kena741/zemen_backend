"""Shared FastAPI dependencies for payment routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.services.chapa_payment_service import ChapaPaymentService
from app.core.services.telebirr_payment_service import TelebirrPaymentService
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_repo import ServiceRepository
from app.persistence.repositories.tax_repo import CountryTaxRepository
from app.persistence.sqlalchemy.deps import get_db


def get_chapa_payment_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ChapaPaymentService:
    return ChapaPaymentService(
        app_settings_repo=AppSettingsRepository(db),
        tax_repo=CountryTaxRepository(db),
        provider_repo=ProviderRepository(db),
        service_repo=ServiceRepository(db),
    )


def get_telebirr_payment_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    chapa: Annotated[ChapaPaymentService, Depends(get_chapa_payment_service)],
) -> TelebirrPaymentService:
    return TelebirrPaymentService(
        db=db,
        app_settings_repo=AppSettingsRepository(db),
        provider_repo=ProviderRepository(db),
        service_repo=ServiceRepository(db),
        chapa_payment_service=chapa,
    )
