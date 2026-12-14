"""Customer API schemas package."""

from app.api.v1.schemas.customer.bookings import (
    BookingOut,
    CancelBookingBody,
    CustomerBookingCreate,
    PayBookingWalletBody,
)
from app.api.v1.schemas.customer.jobs import (
    CustomerJobCreate,
    CustomerJobPatch,
    JobRequestOut,
)
from app.api.v1.schemas.customer.offers import (
    CustomerOfferCreate,
    ServiceOfferOut,
)
from app.api.v1.schemas.customer.profile import (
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
    "CustomerJobCreate",
    "CustomerJobPatch",
    "CustomerOfferCreate",
    "CustomerOut",
    "CustomerPatch",
    "JobRequestOut",
    "PayBookingWalletBody",
    "SavedServiceDetailOut",
    "SavedServiceDetailWrite",
    "SavedServicesOut",
    "SavedServicesWrite",
    "ServiceOfferOut",
]
