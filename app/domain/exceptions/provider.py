"""Provider-specific domain exceptions."""

from __future__ import annotations

from uuid import UUID

from app.domain.exceptions.base import (
    EntityConflictError,
    EntityNotFoundError,
    ValidationError,
)


class ProviderNotFoundError(EntityNotFoundError):
    """Raised when a provider profile cannot be found by ID, user ID, or phone."""

    def __init__(self, identifier: UUID | str, *, by: str = "id") -> None:
        entity_label = "Provider linked to user" if by == "user_id" else "Provider"
        super().__init__(entity_label, str(identifier))


class ProviderPhoneConflictError(EntityConflictError):
    """Raised when a provider phone number conflicts with an existing provider."""

    def __init__(self, phone_number: str) -> None:
        super().__init__(
            message=f"Phone number '{phone_number}' is already in use by another provider.",
            details={"reason": "provider_phone_conflict", "phone_number": phone_number},
        )


class InvalidProviderPhoneError(ValidationError):
    """Raised when a provider phone number is blank or malformed."""

    def __init__(self, message: str = "Invalid provider phone number.", phone_number: str | None = None) -> None:
        details: dict = {"reason": "invalid_provider_phone"}
        if phone_number is not None:
            details["phone_number"] = phone_number
        super().__init__(message, details)


class InvalidFcmTokenError(ValidationError):
    """Raised when an FCM push token is empty or invalid."""

    def __init__(self, message: str = "FCM token must not be empty.") -> None:
        super().__init__(message, details={"reason": "invalid_fcm_token"})


class ProviderUpdateValidationError(ValidationError):
    """Raised when a provider profile update payload has no valid fields."""

    def __init__(self, message: str = "No valid provider fields provided for update.") -> None:
        super().__init__(message, details={"reason": "invalid_provider_update"})


class CompanyNotFoundError(EntityNotFoundError):
    """Raised when a provider's company profile does not exist."""

    def __init__(self, provider_id: UUID | str) -> None:
        super().__init__("Company for provider", str(provider_id))


class CompanyAlreadyExistsError(EntityConflictError):
    """Raised when attempting to create a second company profile for a provider."""

    def __init__(self, provider_id: UUID | str) -> None:
        super().__init__(
            message=f"Company profile already exists for provider '{provider_id}'.",
            details={"reason": "company_already_exists", "provider_id": str(provider_id)},
        )


class CompanyValidationError(ValidationError):
    """Raised when company payload validation fails."""

    def __init__(self, message: str = "Company name is required.") -> None:
        super().__init__(message, details={"reason": "invalid_company_data"})


class ProviderDocumentNotFoundError(EntityNotFoundError):
    """Raised when a provider verification document cannot be found."""

    def __init__(self, document_id: UUID | str) -> None:
        super().__init__("VerifyDocument", str(document_id))


class ProviderDocumentValidationError(ValidationError):
    """Raised when a provider verification document payload is invalid."""

    def __init__(self, message: str = "Invalid verification document payload.") -> None:
        super().__init__(message, details={"reason": "invalid_provider_document"})


class DocumentDeliveryNotFoundError(EntityNotFoundError):
    """Raised when a document delivery for a provider cannot be found."""

    def __init__(self, delivery_id: UUID | str) -> None:
        super().__init__("DocumentDelivery", str(delivery_id))


class DocumentDeliveryValidationError(ValidationError):
    """Raised when a document delivery action is invalid for its delivery type or state."""

    def __init__(self, message: str) -> None:
        super().__init__(message, details={"reason": "invalid_document_delivery"})


class DocumentRequestNotFoundError(EntityNotFoundError):
    """Raised when a provider document request cannot be found."""

    def __init__(self, request_id: UUID | str) -> None:
        super().__init__("ProviderDocumentRequest", str(request_id))


class HandymanNotFoundError(EntityNotFoundError):
    """Raised when a handyman cannot be found or is not owned by the provider."""

    def __init__(self, handyman_id: UUID | str) -> None:
        super().__init__("Handyman", str(handyman_id))


class HandymanConflictError(EntityConflictError):
    """Raised when a handyman operation conflicts with existing records or bookings."""

    def __init__(self, message: str, *, reason: str = "handyman_conflict") -> None:
        super().__init__(message=message, details={"reason": reason})


class HandymanValidationError(ValidationError):
    """Raised when a handyman payload fails validation."""

    def __init__(self, message: str = "Invalid handyman payload.") -> None:
        super().__init__(message, details={"reason": "invalid_handyman_data"})


class PaymentMethodNotFoundError(EntityNotFoundError):
    """Raised when a provider payment method cannot be found or is not owned by the provider."""

    def __init__(self, method_id: UUID | str) -> None:
        super().__init__("PaymentMethod", str(method_id))


class PaymentMethodConflictError(EntityConflictError):
    """Raised when a payment method conflicts with an existing record for the provider."""

    def __init__(
        self,
        message: str = "A payment method with this account already exists.",
        *,
        reason: str = "payment_method_conflict",
    ) -> None:
        super().__init__(message=message, details={"reason": reason})


class PaymentMethodValidationError(ValidationError):
    """Raised when a payment method payload fails validation."""

    def __init__(self, message: str = "Invalid payment method payload.") -> None:
        super().__init__(message, details={"reason": "invalid_payment_method_data"})
