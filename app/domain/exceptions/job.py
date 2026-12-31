"""Job request and bidding domain exceptions."""

from __future__ import annotations

from app.domain.exceptions.base import (
    EntityNotFoundError,
    PermissionDeniedError,
    StateTransitionError,
    ValidationError,
)


class JobRequestNotFoundError(EntityNotFoundError):
    """Raised when a job request cannot be found."""

    def __init__(self, job_id: str) -> None:
        super().__init__("JobRequest", job_id)


class JobRequestPermissionError(PermissionDeniedError):
    """Raised when an actor lacks ownership or access to a job request."""

    def __init__(self, message: str = "You do not own this job request.") -> None:
        super().__init__(message)


class JobRequestValidationError(ValidationError):
    """Raised when a job request or bid payload fails domain validation."""

    def __init__(self, message: str, *, reason: str = "invalid_job_request") -> None:
        super().__init__(message, details={"reason": reason})


class JobRequestStateError(StateTransitionError):
    """Raised when a job request state transition or bid is invalid for its current state."""

    def __init__(
        self,
        message: str,
        *,
        from_state: str = "closed",
        to_state: str = "active",
    ) -> None:
        super().__init__(from_state=from_state, to_state=to_state, reason=message)
