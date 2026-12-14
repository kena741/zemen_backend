"""Shared FastAPI dependencies for provider routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.services.provider import (
    ProviderBookingsService,
    ProviderCompanyService,
    ProviderDocumentService,
    ProviderHandymenService,
    ProviderJobsService,
    ProviderOffersService,
    ProviderPaymentMethodsService,
    ProviderProfileService,
    ProviderServiceManagementService,
)
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.handyman_repo import HandymanRepository
from app.persistence.repositories.job_request_repo import JobRequestRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.provider_company_repo import ProviderCompanyRepository
from app.persistence.repositories.provider_document_request_repo import (
    ProviderDocumentRequestRepository,
)
from app.persistence.repositories.provider_payment_method_repo import (
    ProviderPaymentMethodRepository,
)
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_offer_repo import ServiceOfferRepository
from app.persistence.repositories.service_repo import ServiceRepository
from app.persistence.repositories.verify_document_repo import VerifyDocumentRepository
from app.persistence.sqlalchemy.deps import get_db


def get_provider_profile_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderProfileService:
    return ProviderProfileService(provider_repo=ProviderRepository(db))


def get_provider_company_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderCompanyService:
    return ProviderCompanyService(company_repo=ProviderCompanyRepository(db))


def get_provider_document_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderDocumentService:
    return ProviderDocumentService(
        verify_repo=VerifyDocumentRepository(db),
        doc_type_repo=DocumentTypeRepository(db),
        provider_repo=ProviderRepository(db),
        delivery_repo=DocumentDeliveryRepository(db),
        request_repo=ProviderDocumentRequestRepository(db),
    )


def get_provider_service_management(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderServiceManagementService:
    return ProviderServiceManagementService(
        service_repo=ServiceRepository(db),
        provider_repo=ProviderRepository(db),
    )


def get_provider_bookings_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderBookingsService:
    return ProviderBookingsService(
        booking_repo=MobileBookingRepository(db),
        handyman_repo=HandymanRepository(db),
    )


def get_provider_handymen_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderHandymenService:
    return ProviderHandymenService(handyman_repo=HandymanRepository(db))


def get_provider_payment_methods_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderPaymentMethodsService:
    return ProviderPaymentMethodsService(
        payment_method_repo=ProviderPaymentMethodRepository(db)
    )


def get_provider_jobs_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderJobsService:
    return ProviderJobsService(job_repo=JobRequestRepository(db))


def get_provider_offers_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProviderOffersService:
    return ProviderOffersService(
        offer_repo=ServiceOfferRepository(db),
        booking_repo=MobileBookingRepository(db),
    )
