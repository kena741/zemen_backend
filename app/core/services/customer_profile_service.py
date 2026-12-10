"""Backward-compatible re-export for CustomerProfileService."""

from app.core.services.customer.profile_service import (
    CUSTOMER_ALLOWLISTED_FIELDS,
    CustomerProfileService,
)

__all__ = ["CUSTOMER_ALLOWLISTED_FIELDS", "CustomerProfileService"]
