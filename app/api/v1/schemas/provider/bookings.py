"""Provider booking management API schemas."""

from app.api.v1.schemas.booking import (
    BookingOut,
    MonthlyEarningsOut,
    ServiceProofBody,
    VerifyBookingOtpBody,
)
from app.api.v1.schemas.booking_actions import (
    AssignHandymanBody,
    RejectBookingBody,
    SetBookingStatusBody,
)

__all__ = [
    "AssignHandymanBody",
    "BookingOut",
    "MonthlyEarningsOut",
    "RejectBookingBody",
    "ServiceProofBody",
    "SetBookingStatusBody",
    "VerifyBookingOtpBody",
]
