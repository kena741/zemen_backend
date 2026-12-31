"""Provider custom service offer schemas."""

from __future__ import annotations

from app.api.v1.schemas.offer import ServiceOfferOut
from app.api.v1.schemas.provider.bookings import BookingOut

__all__ = [
    "BookingOut",
    "ServiceOfferOut",
]
