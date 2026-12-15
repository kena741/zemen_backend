"""Unit tests for CustomerBookingsService."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.security.deps import AuthContext
from app.core.services.customer import CustomerBookingsService
from app.domain.booking import BookingDomain
from app.domain.catalog import ServiceDomain
from app.domain.exceptions import (
    EntityNotFoundError,
    PermissionDeniedError,
    StateTransitionError,
    ValidationError,
)
from app.domain.finance import CountryTaxDomain
from app.domain.provider import ProviderDomain
from app.domain.settings import CouponDomain


def _make_booking(
    customer_id=None,
    booking_id=None,
    service_id=None,
    status="pending",
) -> BookingDomain:
    return BookingDomain(
        id=booking_id or uuid4(),
        provider_id=uuid4(),
        customer_id=customer_id or uuid4(),
        service_id=service_id,
        status=status,
        total_amount=500.0,
        payment_completed=False,
        created_at=datetime.now(timezone.utc),
    )


def _make_provider(
    provider_id=None,
    active=True,
    activation_paid=True,
    archived_at=None,
) -> ProviderDomain:
    return ProviderDomain(
        id=provider_id or uuid4(),
        user_id=uuid4(),
        active=active,
        activation_paid=activation_paid,
        archived_at=archived_at,
    )


class TestCustomerBookingsService:
    @pytest.fixture
    def repos(self):
        booking_repo = MagicMock()
        booking_repo.session = MagicMock()
        booking_repo.list_for_customer = AsyncMock()
        booking_repo.get_by_id_enriched = AsyncMock()
        booking_repo.get_by_id = AsyncMock()
        booking_repo.upsert_booking = AsyncMock()
        booking_repo.update_booking_fields = AsyncMock()
        booking_repo.cancel_pending_offers = AsyncMock(return_value=1)
        booking_repo.delete_unpaid_pending = AsyncMock()

        service_repo = MagicMock()
        service_repo.get_by_id = AsyncMock()

        coupon_repo = MagicMock()
        coupon_repo.get_by_code = AsyncMock(return_value=None)

        tax_repo = MagicMock()
        tax_repo.list_all_taxes = AsyncMock(return_value=[])

        provider_repo = MagicMock()
        provider_repo.get_by_id = AsyncMock(side_effect=lambda pid: _make_provider(pid))
        return booking_repo, service_repo, coupon_repo, tax_repo, provider_repo

    @pytest.mark.asyncio
    async def test_get_booking_enforces_ownership_and_404(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        owner_id, other_id, bid = uuid4(), uuid4(), uuid4()
        booking_repo.get_by_id_enriched.return_value = _make_booking(owner_id, bid)
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        found = await svc.get_booking(owner_id, bid)
        assert found.id == bid

        with pytest.raises(PermissionDeniedError):
            await svc.get_booking(other_id, bid)

        booking_repo.get_by_id_enriched.return_value = None
        with pytest.raises(EntityNotFoundError):
            await svc.get_booking(owner_id, bid)

    @pytest.mark.asyncio
    async def test_create_booking_derives_price_coupon_tax_and_initial_state(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, pid, sid = uuid4(), uuid4(), uuid4()
        service_repo.get_by_id.return_value = ServiceDomain(
            id=sid,
            provider_id=pid,
            service_name="Deep House Cleaning",
            price=1000.0,
            discount=10.0,  # 10% -> 900.00 per unit
            service_image=[{"url": "https://example.com/clean.jpg"}],
            active=True,
            status=True,
            approved=True,
            is_archived=False,
        )
        coupon_repo.get_by_code.return_value = CouponDomain(
            id=1,
            title="100 Off",
            code="SAVE100",
            amount=Decimal("100.00"),
            min_amount=Decimal("500.00"),
            active=True,
            is_fix=True,
            expired_at=datetime.now(timezone.utc) + timedelta(days=5),
        )
        tax_repo.list_all_taxes.return_value = [
            CountryTaxDomain(
                id=1,
                name="VAT",
                country="Ethiopia",
                value=15.0,
                type="percentage",
                is_fix=False,
                active=True,
            )
        ]
        booking_repo.upsert_booking.return_value = _make_booking(cid, service_id=sid)

        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )
        await svc.create_booking(
            cid,
            {
                "service_id": sid,
                "booking_date": datetime.now(timezone.utc) + timedelta(days=1),
                "booking_address": {"city": "Addis Ababa", "country": "Ethiopia"},
                "description": "Focus on kitchen",
                "quantity": 2,
                "coupon": "SAVE100",
            },
        )
        sent = booking_repo.upsert_booking.call_args[0][0]
        assert sent["customer_id"] == cid
        assert sent["provider_id"] == pid
        assert sent["service_id"] == sid
        assert sent["service_name"] == "Deep House Cleaning"
        assert sent["service_image"] == "https://example.com/clean.jpg"
        assert sent["price"] == Decimal("1000.00")
        assert sent["sub_total"] == Decimal("1800.00")
        # 1800 - 100 = 1700; 15% VAT = 255.00; total = 1955.00
        assert sent["total_amount"] == Decimal("1955.00")
        assert len(sent["tax_list"]) == 1
        assert sent["tax_list"][0]["amount"] == 255.0
        assert sent["coupon"] == "SAVE100"
        assert sent["status"] == "pending"
        assert sent["payment_status"] == "pending_payment"
        assert sent["payment_completed"] is False
        assert len(sent["otp"]) == 6 and sent["otp"].isdigit()

    @pytest.mark.asyncio
    async def test_create_booking_rejects_unavailable_service_and_bad_coupon(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, sid = uuid4(), uuid4()
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        service_repo.get_by_id.return_value = None
        with pytest.raises(EntityNotFoundError):
            await svc.create_booking(
                cid,
                {
                    "service_id": sid,
                    "booking_date": datetime.now(timezone.utc) + timedelta(hours=1),
                    "booking_address": {"city": "Addis Ababa"},
                },
            )

        service_repo.get_by_id.return_value = ServiceDomain(
            id=sid, provider_id=uuid4(), price=500.0, approved=False
        )
        with pytest.raises(ValidationError):
            await svc.create_booking(
                cid,
                {
                    "service_id": sid,
                    "booking_date": datetime.now(timezone.utc) + timedelta(hours=1),
                    "booking_address": {"city": "Addis Ababa"},
                },
            )

        service_repo.get_by_id.return_value = ServiceDomain(
            id=sid, provider_id=uuid4(), price=500.0, approved=True, active=True, status=True
        )
        coupon_repo.get_by_code.return_value = CouponDomain(
            id=2, title="Expired", code="OLD", amount=Decimal("50"), active=False
        )
        with pytest.raises(ValidationError, match="inactive or has expired"):
            await svc.create_booking(
                cid,
                {
                    "service_id": sid,
                    "booking_date": datetime.now(timezone.utc) + timedelta(hours=1),
                    "booking_address": {"city": "Addis Ababa"},
                    "coupon": "OLD",
                },
            )

    @pytest.mark.asyncio
    async def test_create_booking_prepayment_recurring_and_guards(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, pid, sid = uuid4(), uuid4(), uuid4()
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        service_repo.get_by_id.return_value = ServiceDomain(
            id=sid,
            provider_id=pid,
            service_name="Monthly Pest Control",
            price=1000.0,
            pre_payment=True,
            pre_payment_percent=30.0,
            pricing_type="RECURRING",
            billing_interval="month",
            billing_interval_count=1,
            active=True,
            status=True,
            approved=True,
            is_archived=False,
        )
        booking_repo.upsert_booking.return_value = _make_booking(cid, service_id=sid)

        future_dt = datetime.now(timezone.utc) + timedelta(days=2)
        await svc.create_booking(
            cid,
            {
                "service_id": sid,
                "booking_date": future_dt,
                "booking_address": {"city": "Addis Ababa"},
            },
        )
        sent = booking_repo.upsert_booking.call_args[0][0]
        assert sent["sub_total"] == Decimal("1000.00")
        assert sent["total_amount"] == Decimal("300.00")
        assert sent["current_period_start"] == future_dt
        assert sent["current_period_end"] is not None
        assert sent["service_details"]["fullTotalAmount"] == 1000.0
        assert sent["service_details"]["prePaymentAmount"] == 300.0
        assert sent["service_details"]["remainingAmount"] == 700.0

        # Rejects past booking_date
        with pytest.raises(ValidationError, match="past"):
            await svc.create_booking(
                cid,
                {
                    "service_id": sid,
                    "booking_date": datetime.now(timezone.utc) - timedelta(days=1),
                    "booking_address": {"city": "Addis Ababa"},
                },
            )

        # Rejects inactive / unactivated / archived provider
        provider_repo.get_by_id.side_effect = None
        provider_repo.get_by_id.return_value = _make_provider(pid, activation_paid=False)
        with pytest.raises(ValidationError, match="provider"):
            await svc.create_booking(
                cid,
                {
                    "service_id": sid,
                    "booking_date": future_dt,
                    "booking_address": {"city": "Addis Ababa"},
                },
            )

    @pytest.mark.asyncio
    async def test_cancel_booking_cancels_pending_offers_and_guards_state(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, bid, sid = uuid4(), uuid4(), uuid4()
        booking_repo.get_by_id.return_value = _make_booking(cid, bid, service_id=sid, status="accepted")
        booking_repo.update_booking_fields.return_value = _make_booking(
            cid, bid, service_id=sid, status="cancelled"
        )
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        out = await svc.cancel_booking(cid, bid, reason="Changed mind")
        assert out.status == "cancelled"
        booking_repo.update_booking_fields.assert_awaited_once_with(
            bid, {"status": "cancelled", "reason": "Changed mind"}
        )
        booking_repo.cancel_pending_offers.assert_awaited_once_with(
            booking_id=bid, customer_id=cid, service_id=sid
        )

        with pytest.raises(PermissionDeniedError):
            await svc.cancel_booking(uuid4(), bid)

        booking_repo.get_by_id.return_value = _make_booking(cid, bid, status="completed")
        with pytest.raises(StateTransitionError):
            await svc.cancel_booking(cid, bid)

    @pytest.mark.asyncio
    async def test_complete_booking_transitions_active_statuses_and_guards_state(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, bid = uuid4(), uuid4()
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        for allowed_status in ("accepted", "on_going", "on_the_way", "in_progress", "hold", "pending_approval"):
            booking_repo.update_booking_fields.reset_mock()
            booking_repo.get_by_id.return_value = _make_booking(cid, bid, status=allowed_status)
            booking_repo.update_booking_fields.return_value = _make_booking(
                cid, bid, status="completed"
            )

            out = await svc.complete_booking(cid, bid)
            assert out.status == "completed"
            sent_id, sent_updates = booking_repo.update_booking_fields.call_args[0]
            assert sent_id == bid
            assert sent_updates["status"] == "completed"
            assert isinstance(sent_updates["end_time"], datetime)
            assert "payment_completed" not in sent_updates
            assert "payment_status" not in sent_updates

        with pytest.raises(PermissionDeniedError):
            await svc.complete_booking(uuid4(), bid)

        for disallowed_status in ("pending", "cancelled", "completed", "pending_extra_payment"):
            booking_repo.get_by_id.return_value = _make_booking(cid, bid, status=disallowed_status)
            with pytest.raises(StateTransitionError):
                await svc.complete_booking(cid, bid)

        booking_repo.get_by_id.return_value = None
        with pytest.raises(EntityNotFoundError):
            await svc.complete_booking(cid, bid)

    @pytest.mark.asyncio
    async def test_delete_unpaid_pending_not_found(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, bid = uuid4(), uuid4()
        booking_repo.delete_unpaid_pending.return_value = True
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        await svc.delete_unpaid_pending(cid, bid)
        booking_repo.delete_unpaid_pending.assert_awaited_once_with(bid, cid)

        booking_repo.delete_unpaid_pending.return_value = False
        with pytest.raises(EntityNotFoundError):
            await svc.delete_unpaid_pending(cid, bid)

    @pytest.mark.asyncio
    async def test_pay_with_wallet_delegates(self, repos):
        booking_repo, service_repo, coupon_repo, tax_repo, provider_repo = repos
        cid, uid, bid = uuid4(), uuid4(), uuid4()
        ctx = AuthContext(user_id=uid, email="c@example.com", roles=["customer"], customer_id=cid)
        svc = CustomerBookingsService(
            booking_repo, service_repo, coupon_repo, tax_repo, provider_repo
        )

        with patch(
            "app.core.services.customer.customer_bookings_service.PaymentService.pay_booking_with_wallet",
            new=AsyncMock(return_value={"ok": True, "bookingId": str(bid)}),
        ) as mock_pay:
            res = await svc.pay_with_wallet(ctx, bid, full_obligation=Decimal("500"))
            assert res["ok"] is True
            mock_pay.assert_awaited_once()
