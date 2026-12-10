"""Customer API schemas package."""

from app.api.v1.schemas.customer.bookings import (
    BookingOut,
    CancelBookingBody,
    CustomerBookingCreate,
    PayBookingWalletBody,
)
from app.api.v1.schemas.customer.profile import (
    CustomerCreate,
    CustomerOut,
    CustomerPatch,
)
from app.api.v1.schemas.customer.saved_services import (
    SavedServiceDetailOut,
    SavedServiceDetailWrite,
    SavedServicesOut,
    SavedServicesWrite,
)

__all__ = [
    "BookingOut",
    "CancelBookingBody",
    "CustomerBookingCreate",
    "CustomerCreate",
    "CustomerOut",
    "CustomerPatch",
    "PayBookingWalletBody",
    "SavedServiceDetailOut",
    "SavedServiceDetailWrite",
    "SavedServicesOut",
    "SavedServicesWrite",
]
