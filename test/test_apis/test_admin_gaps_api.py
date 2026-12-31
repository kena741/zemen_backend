"""API tests for admin gap endpoints (dashboard, ops, contact, handymen, push, sms, settle)."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.security.admin_deps import AdminContext
from app.core.services.admin.booking_service import BookingAdminService
from .conftest import ApiTestDbSession


@pytest.fixture
def super_admin_context() -> AdminContext:
    return AdminContext(
        admin_id=uuid4(),
        user_id=uuid4(),
        email="superadmin@lolelink.com",
        full_name="Super Admin",
        role="super_admin",
        permissions=["*"],
    )


def test_compute_hybrid_settlement_happy_path():
    result = BookingAdminService._compute_hybrid_settlement(
        job_total=1000,
        platform_collected=400,
        commission_percent=10,
    )
    assert result is not None
    assert result["jobTotal"] == 1000
    assert result["platformCollected"] == 400
    assert result["cashToProvider"] == 600
    assert result["commissionFee"] == 100
    assert result["walletCredit"] == 300


def test_compute_hybrid_settlement_rejects_over_platform():
    assert (
        BookingAdminService._compute_hybrid_settlement(
            job_total=100,
            platform_collected=50,
            commission_amount=60,
        )
        is None
    )


def test_dashboard_analytics_api(api_client, super_admin_context):
    payload = {
        "range": "30d",
        "revenueBreakdown": {
            "total": 10.0,
            "activationFee": 1.0,
            "commission": 2.0,
            "boostFeatured": 3.0,
            "customerJobPost": 4.0,
            "ads": 0.0,
        },
        "totals": {"walletRows": 1, "bookings": 2, "jobRequests": 3},
    }
    with patch(
        "app.api.v1.routers.admin.dashboard.DashboardAdminService.analytics",
        new=AsyncMock(return_value=payload),
    ):
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.get("/api/v1/admin/dashboard/analytics?range=30d")
        assert res.status_code == 200
        assert res.json()["data"]["range"] == "30d"
        assert res.json()["data"]["revenueBreakdown"]["total"] == 10.0


def test_ops_alert_skipped_when_disabled(api_client, super_admin_context):
    with patch("app.api.v1.routers.admin.ops.settings") as mock_settings:
        mock_settings.OPS_ALERT_SMS_ENABLED = False
        mock_settings.OPS_ALERT_SMS_TO = "+251941024355"
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post("/api/v1/admin/ops-alert", json={"title": "Need review", "count": 2})
        assert res.status_code == 200
        assert res.json() == {"ok": True, "skipped": "disabled"}


def test_contact_messages_list_api(api_client, super_admin_context):
    msg = {
        "id": str(uuid4()),
        "name": "Abebe Kebede",
        "email": "a@example.com",
        "subject": "Hello",
        "message": "Need help",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with patch("app.api.v1.routers.admin.contact._service") as mock_svc_get:
        mock_svc = MagicMock()
        mock_svc.list_messages = AsyncMock(return_value=[msg])
        mock_svc_get.return_value = mock_svc
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.get("/api/v1/admin/contact-messages")
        assert res.status_code == 200
        assert res.json()["data"][0]["name"] == "Abebe Kebede"


def test_bulk_leads_api(api_client, super_admin_context):
    with patch("app.api.v1.routers.admin.customers._get_customer_services") as mock_get:
        mock_svc = MagicMock()
        mock_svc.create_bulk_leads = AsyncMock(
            return_value={"created": [{"id": str(uuid4())}], "failed": [], "ok": True}
        )
        mock_get.return_value = (mock_svc, MagicMock())
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post(
            "/api/v1/admin/customers/bulk-leads",
            json={"leads": [{"first_name": "Sara", "phone": "911223344"}]},
        )
        assert res.status_code == 200
        assert res.json()["ok"] is True


def test_register_customer_api(api_client, super_admin_context):
    customer_id = uuid4()
    with patch("app.api.v1.routers.admin.customers._get_customer_services") as mock_get:
        mock_svc = MagicMock()
        mock_svc.register_lead = AsyncMock(
            return_value={
                "data": {"id": str(customer_id), "user_id": str(uuid4())},
                "temporaryPassword": "Temp1234!",
                "sms": {"sent": True, "recipient": "+251911223344"},
            }
        )
        mock_get.return_value = (mock_svc, MagicMock())
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post(f"/api/v1/admin/customers/{customer_id}/register", json={})
        assert res.status_code == 200
        assert res.json()["temporaryPassword"] == "Temp1234!"


def test_settle_payment_api(api_client, super_admin_context):
    booking_id = uuid4()
    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get:
        mock_svc = mock_get.return_value
        mock_svc.settle_payment = AsyncMock(
            return_value={
                "ok": True,
                "settlement": {
                    "jobTotal": 1000,
                    "platformCollected": 400,
                    "cashToProvider": 600,
                    "commissionFee": 100,
                    "walletCredit": 300,
                },
                "payout": {"skipped": False, "amount": 300, "walletAmount": 1300},
                "status": "completed",
            }
        )
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post(
            f"/api/v1/admin/bookings/{booking_id}/settle-payment",
            json={
                "jobTotal": 1000,
                "platformCollected": 400,
                "commissionPercent": 10,
                "completeJob": True,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["settlement"]["walletCredit"] == 300


def test_handymen_list_api(api_client, super_admin_context):
    handyman_id = uuid4()
    row = MagicMock()
    row.id = handyman_id
    row.provider_id = uuid4()
    row.user_id = None
    row.first_name = "Kidus"
    row.last_name = "Alemu"
    row.email = None
    row.phone_number = "911000111"
    row.user_name = None
    row.user_type = None
    row.category = None
    row.sub_category = None
    row.category_id = None
    row.sub_category_id = None
    row.profile_image = None
    row.country_code = "+251"
    row.address = None
    row.active = True
    row.is_active = True
    row.slug = None
    row.created_at = datetime.now(timezone.utc)

    db = ApiTestDbSession(scalars_return=[row])
    client = api_client(admin_context=super_admin_context, db_session=db)
    res = client.get("/api/v1/admin/handymen")
    assert res.status_code == 200
    assert res.json()["items"][0]["firstName"] == "Kidus"


def test_sms_send_api(api_client, super_admin_context):
    with patch("app.api.v1.routers.admin.sms.get_sms_provider") as mock_provider, patch(
        "app.api.v1.routers.admin.sms.AdminAuditService"
    ) as mock_audit:
        mock_provider.return_value.send_sms = AsyncMock(return_value=True)
        mock_audit.return_value.log_action = AsyncMock()
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post(
            "/api/v1/admin/sms/send",
            json={"recipient": "+251911223344", "message": "Hello"},
        )
        assert res.status_code == 200
        assert res.json() == {"success": True}


def test_push_notify_customer_api(api_client, super_admin_context):
    customer_id = uuid4()
    with patch("app.api.v1.routers.admin.push._customer_service") as mock_get:
        mock_svc = MagicMock()
        mock_svc.send_customer_push = AsyncMock(return_value={"ok": True})
        mock_get.return_value = mock_svc
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post(
            "/api/v1/admin/push/notify",
            json={
                "audience": "customer",
                "customerId": str(customer_id),
                "title": "Hi",
                "body": "There",
                "channel": "push",
            },
        )
        assert res.status_code == 200
        assert res.json()["ok"] is True
        assert res.json()["push"] == {"ok": True}


def test_admin_notifications_list_api(api_client, super_admin_context):
    from types import SimpleNamespace

    notif_id = uuid4()
    row = SimpleNamespace(
        id=notif_id,
        title="New booking",
        description="Needs review",
        type="general",
        is_read=False,
        recipient_role="admin",
        created_at=datetime.now(timezone.utc),
        read_at=None,
        booking_id=None,
        action_url="/admin/bookings",
    )

    db = ApiTestDbSession(scalars_return=[row])
    client = api_client(admin_context=super_admin_context, db_session=db)
    res = client.get("/api/v1/admin/notifications?limit=50")
    assert res.status_code == 200
    body = res.json()
    assert isinstance(body, list)
    assert body[0]["title"] == "New booking"
    assert body[0]["isRead"] is False


def test_admin_storage_upload_api(api_client, super_admin_context):
    from io import BytesIO

    from app.api.v1.routers.admin.storage import get_storage_service

    mock_service = MagicMock()
    mock_service.upload_bytes_async = AsyncMock(
        return_value="https://storage.googleapis.com/bucket/media/abc.png"
    )

    client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
    client.app.dependency_overrides[get_storage_service] = lambda: mock_service
    res = client.post(
        "/api/v1/admin/storage/upload?folder=services",
        files={"file": ("pic.png", BytesIO(b"fake-image"), "image/png")},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["url"].endswith("abc.png")
    assert body["path"].startswith("services/")


def test_admin_storage_create_bucket_api(api_client, super_admin_context):
    from app.api.v1.routers.admin.storage import get_storage_service
    from app.domain.exceptions import EntityConflictError

    mock_service = MagicMock()
    mock_service.create_bucket_async = AsyncMock(
        return_value={
            "name": "zemen_services",
            "location": "US",
            "public_read": True,
            "uniform_bucket_level_access": True,
        }
    )

    client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
    client.app.dependency_overrides[get_storage_service] = lambda: mock_service

    # Valid create -> 201
    res = client.post(
        "/api/v1/admin/storage/buckets",
        json={"bucketName": "zemen_services", "location": "US", "publicRead": True},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "zemen_services"
    assert body["publicRead"] is True
    assert body["uniformBucketLevelAccess"] is True

    # Invalid bucket name -> 422
    bad_res = client.post(
        "/api/v1/admin/storage/buckets",
        json={"bucketName": "INVALID_UPPERCASE"},
    )
    assert bad_res.status_code == 422

    # Duplicate bucket -> 409
    mock_service.create_bucket_async = AsyncMock(
        side_effect=EntityConflictError("Bucket 'zemen_services' already exists.")
    )
    dup_res = client.post(
        "/api/v1/admin/storage/buckets",
        json={"bucketName": "zemen_services"},
    )
    assert dup_res.status_code == 409


def test_admin_services_create_api(api_client, super_admin_context):
    provider_id = uuid4()
    category_id = uuid4()
    sub_category_id = uuid4()
    created = MagicMock()
    created.id = uuid4()
    created.provider_id = provider_id
    created.service_name = "Plumbing"
    created.description = "Fix pipes"
    created.address = "Bole"
    created.category_id = category_id
    created.category_model = {"id": str(category_id), "name": "Home"}
    created.sub_category_id = sub_category_id
    created.sub_category_model = {"id": str(sub_category_id), "name": "Plumber"}
    created.type = "fixed"
    created.service_location_mode = "onsite"
    created.price = 100
    created.discount = None
    created.pre_payment = False
    created.pre_payment_percent = None
    created.service_image = []
    created.video = None
    created.location = None
    created.duration = None
    created.pricing_type = "ONE_TIME"
    created.billing_interval = None
    created.billing_interval_count = None
    created.allows_custom_offer = False
    created.approved = False
    created.feature = False
    created.feature_requested_status = "none"
    created.is_archived = False
    created.status = True
    created.active = True
    created.created_at = datetime.now(timezone.utc)

    with patch(
        "app.api.v1.routers.admin.catalog.admin_catalog.create_service",
        new=AsyncMock(return_value=created),
    ):
        client = api_client(admin_context=super_admin_context, db_session=ApiTestDbSession())
        res = client.post(
            "/api/v1/admin/services",
            json={
                "provider_id": str(provider_id),
                "serviceName": "Plumbing",
                "categoryId": str(category_id),
                "subCategoryId": str(sub_category_id),
                "price": 100,
                "description": "Fix pipes",
                "address": "Bole",
            },
        )
        assert res.status_code == 201
        assert res.json()["serviceName"] == "Plumbing"
