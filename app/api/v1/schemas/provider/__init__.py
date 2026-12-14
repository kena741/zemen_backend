"""Provider API schemas package."""

from app.api.v1.schemas.provider.bookings import (
    AssignHandymanBody,
    BookingOut,
    MonthlyEarningsOut,
    RejectBookingBody,
    ServiceProofBody,
    SetBookingStatusBody,
    VerifyBookingOtpBody,
)
from app.api.v1.schemas.provider.company import (
    CompanyOut,
    CompanyWrite,
)
from app.api.v1.schemas.provider.documents import (
    ProviderDeliveryOut,
    ProviderDocumentOut,
    ProviderDocumentRequestOut,
    ProviderDocumentsBody,
    ProviderDocumentWrite,
    SignedDeliveryUploadBody,
)
from app.api.v1.schemas.provider.handymen import (
    HandymanCreate,
    HandymanOut,
    HandymanPatch,
)
from app.api.v1.schemas.provider.jobs import (
    JobBidCreate,
    JobRequestOut,
)
from app.api.v1.schemas.provider.offers import ServiceOfferOut
from app.api.v1.schemas.provider.payment_methods import (
    PaymentMethodOut,
    PaymentMethodPatch,
    PaymentMethodUpsert,
    PaymentMethodWrite,
)
from app.api.v1.schemas.provider.profile import (
    ProviderOut,
    ProviderPatch,
)
from app.api.v1.schemas.provider.services import (
    ServiceCreate,
    ServiceDeleteResult,
    ServiceOut,
    ServicePatch,
)

__all__ = [
    "AssignHandymanBody",
    "BookingOut",
    "CompanyOut",
    "CompanyWrite",
    "HandymanCreate",
    "HandymanOut",
    "HandymanPatch",
    "JobBidCreate",
    "JobRequestOut",
    "MonthlyEarningsOut",
    "PaymentMethodOut",
    "PaymentMethodPatch",
    "PaymentMethodUpsert",
    "PaymentMethodWrite",
    "ProviderDeliveryOut",
    "ProviderDocumentOut",
    "ProviderDocumentRequestOut",
    "ProviderDocumentWrite",
    "ProviderDocumentsBody",
    "ProviderOut",
    "ProviderPatch",
    "RejectBookingBody",
    "ServiceCreate",
    "ServiceDeleteResult",
    "ServiceOfferOut",
    "ServiceOut",
    "ServicePatch",
    "ServiceProofBody",
    "SetBookingStatusBody",
    "SignedDeliveryUploadBody",
    "VerifyBookingOtpBody",
]
