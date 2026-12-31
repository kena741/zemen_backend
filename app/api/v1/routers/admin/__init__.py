"""Admin domain routers."""

from fastapi import APIRouter

from app.api.v1.routers.admin.auth_rbac import router as auth_rbac_router
from app.api.v1.routers.admin.bookings import router as bookings_router
from app.api.v1.routers.admin.catalog import router as catalog_router
from app.api.v1.routers.admin.contact import router as contact_router
from app.api.v1.routers.admin.content import router as content_router
from app.api.v1.routers.admin.crm import router as crm_router
from app.api.v1.routers.admin.customers import router as customers_router
from app.api.v1.routers.admin.dashboard import router as dashboard_router
from app.api.v1.routers.admin.documents import router as documents_router
from app.api.v1.routers.admin.finance import router as finance_router
from app.api.v1.routers.admin.handymen import router as handymen_router
from app.api.v1.routers.admin.legacy import router as legacy_admin_router
from app.api.v1.routers.admin.notifications import router as notifications_router
from app.api.v1.routers.admin.ops import router as ops_router
from app.api.v1.routers.admin.providers import router as providers_router
from app.api.v1.routers.admin.push import router as push_router
from app.api.v1.routers.admin.settings import router as settings_router
from app.api.v1.routers.admin.sms import router as sms_router
from app.api.v1.routers.admin.storage import router as storage_router
from app.api.v1.routers.admin.users import router as users_router
from app.api.v1.routers.admin.verification import router as verification_router

admin_v1_router = APIRouter()
admin_v1_router.include_router(auth_rbac_router)
admin_v1_router.include_router(providers_router)
admin_v1_router.include_router(customers_router)
admin_v1_router.include_router(verification_router)
admin_v1_router.include_router(catalog_router)
admin_v1_router.include_router(bookings_router)
admin_v1_router.include_router(finance_router)
admin_v1_router.include_router(documents_router)
admin_v1_router.include_router(crm_router)
admin_v1_router.include_router(content_router)
admin_v1_router.include_router(settings_router)
admin_v1_router.include_router(dashboard_router)
admin_v1_router.include_router(ops_router)
admin_v1_router.include_router(contact_router)
admin_v1_router.include_router(handymen_router)
admin_v1_router.include_router(notifications_router)
admin_v1_router.include_router(storage_router)
admin_v1_router.include_router(push_router)
admin_v1_router.include_router(sms_router)
admin_v1_router.include_router(users_router)
admin_v1_router.include_router(legacy_admin_router)

# Alias for backward compatibility with `api_v1_router.include_router(admin.router)`
router = admin_v1_router

__all__ = [
    "admin_v1_router",
    "auth_rbac_router",
    "bookings_router",
    "catalog_router",
    "contact_router",
    "content_router",
    "crm_router",
    "customers_router",
    "dashboard_router",
    "documents_router",
    "finance_router",
    "handymen_router",
    "legacy_admin_router",
    "notifications_router",
    "ops_router",
    "providers_router",
    "push_router",
    "router",
    "settings_router",
    "sms_router",
    "storage_router",
    "users_router",
    "verification_router",
]
