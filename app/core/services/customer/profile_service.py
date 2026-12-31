"""Core service for customer profiles, allowlisted updates, and uniqueness checks."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.utils.phone import normalize_ethiopian_phone
from app.domain.customer import CustomerDomain
from app.domain.exceptions.base import ValidationError
from app.domain.exceptions.customer import (
    CustomerEmailConflictError,
    CustomerNotFoundError,
    CustomerPhoneConflictError,
    InvalidCustomerEmailError,
    InvalidCustomerFcmTokenError,
    InvalidCustomerPhoneError,
)
from app.persistence.repositories.customer_repo import CustomerRepository


class CustomerProfileService:
    """Service managing customer profile retrieval, lookup, updates, and archival."""

    def __init__(self, customer_repo: CustomerRepository) -> None:
        self.customer_repo = customer_repo

    async def get_profile(self, customer_id: UUID) -> CustomerDomain:
        customer = await self.customer_repo.get_by_id(customer_id)
        if not customer:
            raise CustomerNotFoundError(customer_id)
        return customer

    async def get_profile_by_user_id(self, user_id: UUID) -> CustomerDomain | None:
        return await self.customer_repo.get_by_user_id(user_id)

    async def get_profile_by_email(self, email: str) -> CustomerDomain:
        cleaned_email = email.strip().lower()
        if not cleaned_email:
            raise InvalidCustomerEmailError("Email must not be empty.")
        customer = await self.customer_repo.get_by_email(cleaned_email)
        if not customer:
            raise CustomerNotFoundError(cleaned_email, by="email")
        return customer

    async def get_profile_by_phone(self, phone: str) -> CustomerDomain:
        cleaned_phone = phone.strip()
        if not cleaned_phone:
            raise InvalidCustomerPhoneError("Phone number must not be empty.")
        customer = await self.customer_repo.get_by_phone(cleaned_phone)
        if not customer:
            raise CustomerNotFoundError(cleaned_phone, by="phone")
        return customer

    async def lookup_profile(
        self,
        *,
        customer_id: UUID | None = None,
        phone: str | None = None,
        email: str | None = None,
    ) -> CustomerDomain:
        if customer_id is not None:
            return await self.get_profile(customer_id)
        if phone is not None:
            return await self.get_profile_by_phone(phone)
        if email is not None:
            return await self.get_profile_by_email(email)
        raise ValidationError("Provide 'customerId', 'phone', or 'email' query parameter.")

    async def is_phone_registered(self, phone: str, exclude_id: UUID | None = None) -> bool:
        return await self.customer_repo.is_phone_registered(phone, exclude_id)

    async def is_email_registered(self, email: str, exclude_id: UUID | None = None) -> bool:
        return await self.customer_repo.is_email_registered(email, exclude_id)

    async def update_profile(self, customer_id: UUID, patch: dict[str, Any]) -> CustomerDomain:
        clean_patch = {k: v for k, v in patch.items() if v is not None}

        if "phone" in clean_patch:
            raw_phone = str(clean_patch["phone"]).strip()
            if not raw_phone:
                raise InvalidCustomerPhoneError("Phone number must not be empty.")
            norm_phone = normalize_ethiopian_phone(raw_phone)
            if await self.is_phone_registered(norm_phone, exclude_id=customer_id):
                raise CustomerPhoneConflictError(raw_phone)
            clean_patch["phone"] = norm_phone

        if "email" in clean_patch:
            raw_email = str(clean_patch["email"]).strip().lower()
            if not raw_email:
                raise InvalidCustomerEmailError("Email must not be empty.")
            if await self.is_email_registered(raw_email, exclude_id=customer_id):
                raise CustomerEmailConflictError(raw_email)
            clean_patch["email"] = raw_email

        if "fcm_token" in clean_patch:
            raw_token = str(clean_patch["fcm_token"]).strip()
            if not raw_token:
                raise InvalidCustomerFcmTokenError()
            clean_patch["fcm_token"] = raw_token

        updated = await self.customer_repo.update_customer(customer_id, clean_patch)
        if not updated:
            raise CustomerNotFoundError(customer_id)
        return updated

    async def archive_profile(self, customer_id: UUID) -> CustomerDomain:
        archived = await self.customer_repo.archive(customer_id, True)
        if not archived:
            raise CustomerNotFoundError(customer_id)
        return archived
