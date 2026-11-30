"""Domain exceptions for core business logic and state validation.

Services raise these domain-specific exceptions. The API layer / exception handlers
translate them into standard HTTP status responses.
"""

from __future__ import annotations


class DomainException(Exception):
    """Base class for all business domain exceptions."""

    def __init__(self, message: str = "A domain error occurred", details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class EntityNotFoundError(DomainException):
    """Raised when an entity requested by ID or unique key is not found."""

    def __init__(self, entity_name: str, identifier: str | int) -> None:
        super().__init__(
            message=f"{entity_name} with identifier '{identifier}' was not found.",
            details={"entity": entity_name, "identifier": str(identifier)},
        )


class EntityConflictError(DomainException):
    """Raised when creating an entity violates uniqueness or a business conflict."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message, details)


class AuthenticationError(DomainException):
    """Raised on invalid credentials, expired session, or unverified identity."""

    def __init__(self, message: str = "Authentication failed", details: dict | None = None) -> None:
        super().__init__(message, details)


class InvalidCredentialsError(AuthenticationError):
    """Raised when login identifier or password is missing or does not match."""

    def __init__(
        self,
        message: str = "Invalid email/phone or password.",
        details: dict | None = None,
    ) -> None:
        merged_details = {"reason": "invalid_credentials", **(details or {})}
        super().__init__(message, merged_details)


class AccountInactiveError(AuthenticationError):
    """Raised when an authenticated account has been deactivated or soft-deleted."""

    def __init__(
        self,
        message: str = "This account has been deactivated. Please contact support.",
        details: dict | None = None,
    ) -> None:
        merged_details = {"reason": "account_inactive", **(details or {})}
        super().__init__(message, merged_details)


class InvalidRefreshTokenError(AuthenticationError):
    """Raised when a refresh token is missing, expired, revoked, or unknown."""

    def __init__(
        self,
        message: str = "Invalid or expired refresh token.",
        details: dict | None = None,
    ) -> None:
        merged_details = {"reason": "invalid_refresh_token", **(details or {})}
        super().__init__(message, merged_details)


class PermissionDeniedError(DomainException):
    """Raised when an actor attempts an action forbidden to their role."""

    def __init__(self, message: str = "Permission denied", details: dict | None = None) -> None:
        super().__init__(message, details)


class RoleMismatchError(PermissionDeniedError):
    """Raised when a user's linked profiles do not include the required role."""

    def __init__(self, required_role: str, actual_roles: list[str] | None = None) -> None:
        details: dict = {"reason": "role_mismatch", "required_role": required_role}
        if actual_roles is not None:
            details["actual_roles"] = actual_roles
        super().__init__(
            message=f"Account does not possess the required '{required_role}' role.",
            details=details,
        )


class ValidationError(DomainException):
    """Raised when business validation rules fail."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message, details)


class InvalidOtpError(ValidationError):
    """Raised when an OTP code or verification session is invalid, expired, or already used."""

    def __init__(
        self,
        message: str = "Invalid or expired verification code.",
        details: dict | None = None,
    ) -> None:
        merged_details = {"reason": "invalid_or_expired_otp", **(details or {})}
        super().__init__(message, merged_details)


class StateTransitionError(DomainException):
    """Raised when an entity lifecycle transition is invalid."""

    def __init__(self, from_state: str, to_state: str, reason: str | None = None) -> None:
        msg = f"Invalid state transition from '{from_state}' to '{to_state}'."
        if reason:
            msg += f" Reason: {reason}"
        super().__init__(msg, details={"from_state": from_state, "to_state": to_state})


class PaymentProcessingError(DomainException):
    """Raised when a payment transaction verification or wallet debit fails."""

    def __init__(self, message: str, tx_ref: str | None = None, details: dict | None = None) -> None:
        details = details or {}
        if tx_ref:
            details["tx_ref"] = tx_ref
        super().__init__(message, details)

