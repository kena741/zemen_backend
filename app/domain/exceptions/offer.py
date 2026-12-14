"""Custom service offer domain exceptions."""

from __future__ import annotations

from uuid import UUID

from app.domain.exceptions.base import (
    EntityConflictError,
    EntityNotFoundError,
    PermissionDeniedError,
    StateTransitionError,
    ValidationError,
)


class ServiceOfferNotFoundError(EntityNotFoundError):
    """Raised when a service offer cannot be found."""

    def __init__(self, identifier: UUID | str, *, entity_name: str = "ServiceOffer") -> None:
        super().__init__(entity_name, str(identifier))


class ServiceOfferPermissionError(PermissionDeniedError):
    """Raised when an actor lacks ownership or access to a service offer."""

    def __init__(self, message: str = "You do not own this offer.") -> None:
        super().__init__(message)


class ServiceOfferValidationError(ValidationError):
    """Raised when a service offer payload or target service fails validation."""

    def __init__(self, message: str, *, reason: str = "invalid_service_offer") -> None:
        super().__init__(message, details={"reason": reason})


class ServiceOfferConflictError(EntityConflictError):
    """Raised when a service offer operation conflicts with an existing offer or booking."""

    def __init__(self, message: str, *, reason: str = "service_offer_conflict") -> None:
        super().__init__(message, details={"reason": reason})


class ServiceOfferStateError(StateTransitionError):
    """Raised when a service offer state transition is invalid for its current status or expiry."""

    def __init__(
        self,
        from_state: str,
        to_state: str,
        reason: str | None = None,
    ) -> None:
        super().__init__(from_state=from_state, to_state=to_state, reason=reason)
