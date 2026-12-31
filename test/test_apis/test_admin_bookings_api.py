"""Integration tests for Admin Bookings API endpoints."""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.security.admin_deps import AdminContext
from app.domain.booking import (
    BookingDetailDomain,
    BookingDocumentDomain,
    BookingWalletLedgerItemDomain,
)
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


def test_list_bookings_endpoint(api_client, super_admin_context):
    booking_id = uuid4()
    mock_b = BookingDetailDomain(
        id=booking_id,
        provider_id=uuid4(),
        customer_id=uuid4(),
        service_id=uuid4(),
        service_name="Office Cleaning",
        customer_name="Dawit Bekele",
        provider_name="Provider Martha",
        price=850.0,
        total_amount=850.0,
        quantity=1,
        booking_date=datetime.now(timezone.utc),
        payment_completed=True,
        status="in_progress",
        is_archived=False,
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.list_bookings = AsyncMock(return_value=[mock_b])

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.get("/api/v1/admin/bookings")

        assert res.status_code == 200
        data = res.json()["data"]
        assert len(data) == 1
        assert data[0]["id"] == str(booking_id)
        assert data[0]["serviceName"] == "Office Cleaning"
        assert data[0]["totalAmount"] == 850.0
        assert data[0]["paymentCompleted"] is True


def test_get_bookings_badge_count(api_client, super_admin_context):
    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.count_badge = AsyncMock(return_value=7)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.get("/api/v1/admin/bookings/badge-count")

        assert res.status_code == 200
        assert res.json() == {"count": 7}


def test_get_commission_config(api_client, super_admin_context):
    db = ApiTestDbSession()
    client = api_client(admin_context=super_admin_context, db_session=db)
    res = client.get("/api/v1/admin/bookings/commission-config")

    assert res.status_code == 200
    data = res.json()
    assert "defaultCommissionRate" in data
    assert data["defaultCommissionRate"] == 10.0


def test_get_booking_by_id(api_client, super_admin_context):
    booking_id = uuid4()
    mock_b = BookingDetailDomain(
        id=booking_id,
        provider_id=uuid4(),
        customer_id=uuid4(),
        service_id=uuid4(),
        service_name="Dry Cleaning",
        customer_name="Sara Ahmed",
        provider_name="Provider Kebede",
        price=400.0,
        total_amount=400.0,
        quantity=1,
        booking_date=datetime.now(timezone.utc),
        payment_completed=False,
        status="pending",
        is_archived=False,
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.get_booking = AsyncMock(return_value=mock_b)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.get(f"/api/v1/admin/bookings/{booking_id}")

        assert res.status_code == 200
        data = res.json()["data"]
        assert data["id"] == str(booking_id)
        assert data["serviceName"] == "Dry Cleaning"


def test_update_booking_status_endpoint(api_client, super_admin_context):
    booking_id = uuid4()
    from app.domain.booking import BookingTransitionResultDomain

    mock_res = BookingTransitionResultDomain(
        ok=True,
        status="completed",
        unchanged=False,
        provider_payout=720.0,
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.update_status = AsyncMock(return_value=mock_res)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.patch(
            f"/api/v1/admin/bookings/{booking_id}/status",
            json={
                "status": "completed",
                "applyCommission": True,
                "commissionPercent": 10.0,
            },
        )

        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["status"] == "completed"
        assert body["providerPayout"] == 720.0


def test_update_booking_note_endpoint(api_client, super_admin_context):
    booking_id = uuid4()
    mock_b = BookingDetailDomain(
        id=booking_id,
        provider_id=uuid4(),
        customer_id=uuid4(),
        service_id=uuid4(),
        service_name="Painting",
        customer_name="John Doe",
        provider_name="Paint Pros",
        price=1500.0,
        total_amount=1500.0,
        quantity=1,
        booking_date=datetime.now(timezone.utc),
        payment_completed=True,
        status="accepted",
        admin_note="Follow up tomorrow morning",
        is_archived=False,
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.update_note = AsyncMock(return_value=mock_b)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.patch(
            f"/api/v1/admin/bookings/{booking_id}/note",
            json={"adminNote": "Follow up tomorrow morning"},
        )

        assert res.status_code == 200
        assert res.json()["data"]["adminNote"] == "Follow up tomorrow morning"


def test_delete_booking_endpoint(api_client, super_admin_context):
    booking_id = uuid4()

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.delete_booking = AsyncMock(return_value=None)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.delete(f"/api/v1/admin/bookings/{booking_id}")

        assert res.status_code == 200
        assert res.json() == {"ok": True}


def test_initiate_and_verify_payment_endpoint(api_client, super_admin_context):
    booking_id = uuid4()

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.initiate_payment = AsyncMock(
            return_value={
                "status": "success",
                "checkout_url": "https://checkout.chapa.co/pay/123",
                "tx_ref": "bkg-12345",
                "booking_id": booking_id,
                "amount": 500.0,
            }
        )
        mock_svc.verify_payment = AsyncMock(
            return_value={
                "status": "success",
                "booking_id": str(booking_id),
                "amount": 500.0,
                "message": "Payment verified successfully",
            }
        )

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)

        # Body-based initiate payment
        res_init = client.post(
            "/api/v1/admin/bookings/payment",
            json={"bookingId": str(booking_id), "phoneNumber": "+251911000000"},
        )
        assert res_init.status_code == 200
        assert res_init.json()["checkoutUrl"] == "https://checkout.chapa.co/pay/123"

        # Body-based verify payment
        res_ver = client.post(
            "/api/v1/admin/bookings/payment/verify",
            json={"bookingId": str(booking_id)},
        )
        assert res_ver.status_code == 200
        assert res_ver.json()["status"] == "success"


def test_get_wallet_ledger_endpoint(api_client, super_admin_context):
    booking_id = uuid4()
    item = BookingWalletLedgerItemDomain(
        id=uuid4(),
        user_id=uuid4(),
        amount="450.00",
        is_credit=True,
        payment_type="payout",
        type="booking_payout",
        note="Payout for completed booking",
        created_date=datetime.now(timezone.utc),
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.get_wallet_ledger = AsyncMock(return_value=[item])

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.get(f"/api/v1/admin/bookings/{booking_id}/wallet-ledger")

        assert res.status_code == 200
        data = res.json()["data"]
        assert len(data) == 1
        assert data[0]["paymentType"] == "payout"
        assert data[0]["isCredit"] is True


def test_get_booking_by_id_returns_detail_extras(api_client, super_admin_context):
    booking_id = uuid4()
    mock_b = BookingDetailDomain(
        id=booking_id,
        provider_id=uuid4(),
        customer_id=uuid4(),
        service_id=uuid4(),
        service_name="Recurring Cleaning",
        price=10000.0,
        total_amount=10000.0,
        sub_total=10000.0,
        discount="500",
        service_image="https://cdn.example.com/a.jpg",
        otp="123456",
        reason=None,
        provider_myself=True,
        extra_charge_amount="250",
        extra_charge_model={"chargeDetail": "Deep clean"},
        coupon="SAVE10",
        next_cycle_due=True,
        archive_note="Old",
        payment_id="8f1d3a8e-1111-4444-8888-1234567890ab",
        hire_stage="testing",
        needs_discussion=True,
        clearance_meta={
            "providerSalary": 10000.0,
            "paymentPlan": "half",
            "fromEreft": False,
            "customerMonthly": 11000.0,
            "platformFee": 1000.0,
            "agreementFeeFirstMonth": 1500.0,
        },
        clearance_suggestion={
            "platformFee": 1000.0,
            "customerMonthly": 11000.0,
            "agreementFee": 1500.0,
            "agreementRate": 0.15,
            "firstDayDue": 7000.0,
            "biweeklyDue": 5500.0,
            "monthStartDue": 11000.0,
            "firstMonthTotal": 12500.0,
        },
        company_name="Acme Agency",
        from_ereft=False,
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.get_booking = AsyncMock(return_value=mock_b)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.get(f"/api/v1/admin/bookings/{booking_id}")

        assert res.status_code == 200
        data = res.json()["data"]
        assert data["subTotal"] == 10000.0
        assert data["serviceImage"] == "https://cdn.example.com/a.jpg"
        assert data["otp"] == "123456"
        assert data["providerMySelf"] is True
        assert data["extraChargeModel"] == {"chargeDetail": "Deep clean"}
        assert data["coupon"] == "SAVE10"
        assert data["nextCycleDue"] is True
        assert data["paymentId"] == "8f1d3a8e-1111-4444-8888-1234567890ab"
        assert data["hireStage"] == "testing"
        assert data["clearanceMeta"]["platformFee"] == 1000.0
        assert data["clearanceSuggestion"]["firstDayDue"] == 7000.0
        assert data["companyName"] == "Acme Agency"
        assert data["fromEreft"] is False


def test_patch_booking_clearance_endpoint(api_client, super_admin_context):
    booking_id = uuid4()
    mock_b = BookingDetailDomain(
        id=booking_id,
        provider_id=uuid4(),
        customer_id=uuid4(),
        admin_commission=1000.0,
        clearance_meta={
            "providerSalary": 10000.0,
            "paymentPlan": "half",
            "fromEreft": False,
            "customerMonthly": 11000.0,
            "platformFee": 1000.0,
            "agreementFeeFirstMonth": 1500.0,
        },
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.patch_booking = AsyncMock(return_value=mock_b)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.patch(
            f"/api/v1/admin/bookings/{booking_id}",
            json={"clearanceMeta": {"providerSalary": 10000, "paymentPlan": "half"}},
        )

        assert res.status_code == 200
        mock_svc.patch_booking.assert_awaited_once()
        kwargs = mock_svc.patch_booking.await_args.kwargs
        assert kwargs["clearance_meta"] == {"providerSalary": 10000.0, "paymentPlan": "half"}
        assert res.json()["data"]["clearanceMeta"]["platformFee"] == 1000.0


def test_patch_booking_hire_stage_and_note_endpoint(api_client, super_admin_context):
    booking_id = uuid4()
    mock_b = BookingDetailDomain(
        id=booking_id,
        provider_id=uuid4(),
        customer_id=uuid4(),
        hire_stage="hired",
        admin_note="dec 19",
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.patch_booking = AsyncMock(return_value=mock_b)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)
        res = client.patch(
            f"/api/v1/admin/bookings/{booking_id}",
            json={"hireStage": "hired", "adminNote": "dec 19"},
        )

        assert res.status_code == 200
        kwargs = mock_svc.patch_booking.await_args.kwargs
        assert kwargs["hire_stage"] == "hired"
        assert kwargs["admin_note"] == "dec 19"
        assert res.json()["data"]["hireStage"] == "hired"
        assert res.json()["data"]["adminNote"] == "dec 19"


def test_booking_documents_endpoints(api_client, super_admin_context):
    booking_id = uuid4()
    doc_id = uuid4()
    now = datetime.now(timezone.utc)
    mock_doc = BookingDocumentDomain(
        id=doc_id,
        booking_id=booking_id,
        doc_type="health",
        storage_url="https://cdn.example.com/doc.pdf",
        file_name="health.pdf",
        uploaded_at=now,
    )

    with patch("app.api.v1.routers.admin.bookings._get_booking_service") as mock_get_svc:
        mock_svc = mock_get_svc.return_value
        mock_svc.list_documents = AsyncMock(return_value=[mock_doc])
        mock_svc.add_document = AsyncMock(return_value=mock_doc)
        mock_svc.delete_document = AsyncMock(return_value=None)

        db = ApiTestDbSession()
        client = api_client(admin_context=super_admin_context, db_session=db)

        res_list = client.get(f"/api/v1/admin/bookings/{booking_id}/documents")
        assert res_list.status_code == 200
        assert res_list.json()["data"][0]["type"] == "health"
        assert res_list.json()["data"][0]["fileName"] == "health.pdf"

        res_add = client.post(
            f"/api/v1/admin/bookings/{booking_id}/documents",
            json={
                "docType": "health",
                "storageUrl": "https://cdn.example.com/doc.pdf",
                "fileName": "health.pdf",
            },
        )
        assert res_add.status_code == 200
        assert res_add.json()["ok"] is True

        res_del = client.delete(
            f"/api/v1/admin/bookings/{booking_id}/documents?docId={doc_id}"
        )
        assert res_del.status_code == 200
        assert res_del.json() == {"ok": True}
        mock_svc.delete_document.assert_awaited_once()

