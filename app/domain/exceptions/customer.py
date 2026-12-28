"""Customer-specific domain exceptions."""

from __future__ import annotations

from uuid import UUID

from app.domain.exceptions.base import (
    EntityConflictError,
    EntityNotFoundError,
    ValidationError,
)


class CustomerNotFoundError(EntityNotFoundError):
    """Raised when a customer profile cannot be found by ID, user ID, phone, or email."""

    def __init__(self, identifier: UUID | str, *, by: str = "id") -> None:
        entity_label = "Customer linked to user" if by == "user_id" else "Customer"
        super().__init__(entity_label, str(identifier))


class CustomerPhoneConflictError(EntityConflictError):
    """Raised when a customer phone number conflicts with an existing customer."""

    def __init__(self, phone: str) -> None:
        super().__init__(
            message=f"Phone number '{phone}' is already registered to another account.",
            details={"reason": "customer_phone_conflict", "phone": phone},
        )


class CustomerEmailConflictError(EntityConflictError):
    """Raised when a customer email conflicts with an existing customer."""

    def __init__(self, email: str) -> None:
        super().__init__(
            message=f"Email '{email}' is already registered to another account.",
            details={"reason": "customer_email_conflict", "email": email},
        )


class InvalidCustomerPhoneError(ValidationError):
    """Raised when a customer phone number is blank or malformed."""

    def __init__(self, message: str = "Invalid customer phone number.", phone: str | None = None) -> None:
        details: dict = {"reason": "invalid_customer_phone"}
        if phone is not None:
            details["phone"] = phone
        super().__init__(message, details)


class InvalidCustomerEmailError(ValidationError):
    """Raised when a customer email is blank or malformed."""

    def __init__(self, message: str = "Email must not be empty.", email: str | None = None) -> None:
        details: dict = {"reason": "invalid_customer_email"}
        if email is not None:
            details["email"] = email
        super().__init__(message, details)


class InvalidCustomerFcmTokenError(ValidationError):
    """Raised when a customer FCM push token is empty or invalid."""

    def __init__(self, message: str = "FCM token must not be empty.") -> None:
        super().__init__(message, details={"reason": "invalid_fcm_token"})


class CustomerUpdateValidationError(ValidationError):
    """Raised when a customer profile update payload has no valid fields."""

    def __init__(self, message: str = "No valid customer fields provided for update.") -> None:
        super().__init__(message, details={"reason": "invalid_customer_update"})


class CustomerDocumentNotFoundError(EntityNotFoundError):
    """Raised when a customer verification document cannot be found."""

    def __init__(self, document_id: UUID | str) -> None:
        super().__init__("CustomerVerifyDocument", str(document_id))


class CustomerDocumentValidationError(ValidationError):
    """Raised when a customer verification document payload is invalid."""

    def __init__(self, message: str = "Invalid customer verification document payload.") -> None:
        super().__init__(message, details={"reason": "invalid_customer_document"})
