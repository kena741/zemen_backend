"""Shared FastAPI dependencies for customer routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.services.customer import (
    CustomerBookingsService,
    CustomerDocumentService,
    CustomerJobsService,
    CustomerOffersService,
    CustomerProfileService,
    CustomerSavedServicesService,
)
from app.persistence.repositories.coupon_repo import CouponRepository
from app.persistence.repositories.customer_document_request_repo import (
    CustomerDocumentRequestRepository,
)
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.customer_verify_document_repo import (
    CustomerVerifyDocumentRepository,
)
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.job_request_repo import JobRequestRepository
from app.persistence.repositories.mobile_booking_repo import MobileBookingRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.saved_services_repo import SavedServicesRepository
from app.persistence.repositories.service_offer_repo import ServiceOfferRepository
from app.persistence.repositories.service_repo import ServiceRepository
from app.persistence.repositories.tax_repo import CountryTaxRepository
from app.persistence.sqlalchemy.deps import get_db


def get_customer_profile_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerProfileService:
    return CustomerProfileService(CustomerRepository(db))


def get_customer_saved_services_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerSavedServicesService:
    return CustomerSavedServicesService(SavedServicesRepository(db))


def get_customer_bookings_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerBookingsService:
    return CustomerBookingsService(
        booking_repo=MobileBookingRepository(db),
        service_repo=ServiceRepository(db),
        coupon_repo=CouponRepository(db),
        tax_repo=CountryTaxRepository(db),
        provider_repo=ProviderRepository(db),
    )


def get_customer_jobs_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerJobsService:
    return CustomerJobsService(job_repo=JobRequestRepository(db))


def get_customer_offers_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerOffersService:
    return CustomerOffersService(
        offer_repo=ServiceOfferRepository(db),
        service_repo=ServiceRepository(db),
    )


def get_customer_document_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CustomerDocumentService:
    return CustomerDocumentService(
        verify_repo=CustomerVerifyDocumentRepository(db),
        doc_type_repo=DocumentTypeRepository(db),
        delivery_repo=DocumentDeliveryRepository(db),
        request_repo=CustomerDocumentRequestRepository(db),
    )
