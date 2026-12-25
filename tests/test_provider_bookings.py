"""Unit tests for ProviderBookingsService."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.services.provider.provider_bookings_service import ProviderBookingsService
from app.domain.booking import BookingDomain
from app.domain.exceptions import (
    EntityNotFoundError,
    PermissionDeniedError,
    StateTransitionError,
    ValidationError,
)


def _make_booking(provider_id=None, booking_id=None, status="pending", otp="123456") -> BookingDomain:
    return BookingDomain(
        id=booking_id or uuid4(),
        provider_id=provider_id or uuid4(),
        customer_id=uuid4(),
        status=status,
        otp=otp,
        total_amount=500.0,
        payment_completed=True,
        created_at=datetime.now(timezone.utc),
    )


class TestProviderBookingsService:
    @pytest.fixture
    def repos(self):
        booking_repo = MagicMock()
        booking_repo.list_for_provider = AsyncMock()
        booking_repo.get_by_id_enriched = AsyncMock()
        booking_repo.get_by_id = AsyncMock()
        booking_repo.get_monthly_earnings = AsyncMock()
        booking_repo.update_booking_fields = AsyncMock()
        booking_repo.has_refund_transaction = AsyncMock()
        booking_repo.get_escrow_amount = AsyncMock()
        booking_repo.credit_customer_wallet_refund = AsyncMock()

        handyman_repo = MagicMock()
        handyman_repo.get_by_id = AsyncMock()
        return booking_repo, handyman_repo

    @pytest.mark.asyncio
    async def test_get_booking_enforces_ownership(self, repos):
        booking_repo, handyman_repo = repos
        owner_id, other_id, bid = uuid4(), uuid4(), uuid4()
        booking_repo.get_by_id_enriched.return_value = _make_booking(owner_id, bid)
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        found = await svc.get_booking(owner_id, bid)
        assert found.id == bid

        with pytest.raises(PermissionDeniedError):
            await svc.get_booking(other_id, bid)

    @pytest.mark.asyncio
    async def test_accept_and_decline_transitions(self, repos):
        booking_repo, handyman_repo = repos
        pid, bid = uuid4(), uuid4()
        booking_repo.get_by_id.return_value = _make_booking(pid, bid, status="pending")
        booking_repo.update_booking_fields.return_value = _make_booking(pid, bid, status="accepted")
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        accepted = await svc.accept_booking(pid, bid)
        assert accepted.status == "accepted"

        booking_repo.get_by_id.return_value = _make_booking(pid, bid, status="completed")
        with pytest.raises(StateTransitionError):
            await svc.decline_booking(pid, bid, reason="Too late")

    @pytest.mark.asyncio
    async def test_complete_booking_requires_matching_otp(self, repos):
        booking_repo, handyman_repo = repos
        pid, bid = uuid4(), uuid4()
        booking_repo.get_by_id.return_value = _make_booking(pid, bid, status="on_going", otp="654321")
        booking_repo.update_booking_fields.return_value = _make_booking(pid, bid, status="completed")
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        with pytest.raises(ValidationError, match="OTP"):
            await svc.transition_status(pid, bid, "completed", otp="000000")

        completed = await svc.transition_status(pid, bid, "completed", otp="654321")
        assert completed.status == "completed"

    @pytest.mark.asyncio
    async def test_verify_otp_unauthenticated_check(self, repos):
        booking_repo, handyman_repo = repos
        bid = uuid4()
        booking_repo.get_by_id.return_value = _make_booking(uuid4(), bid, otp="123456")
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        assert await svc.verify_otp(bid, "123456") is True
        assert await svc.verify_otp(bid, "999999") is False

        booking_repo.get_by_id.return_value = None
        with pytest.raises(EntityNotFoundError):
            await svc.verify_otp(bid, "123456")

    @pytest.mark.asyncio
    async def test_assign_handyman_checks_provider_ownership(self, repos):
        booking_repo, handyman_repo = repos
        pid, bid, hid = uuid4(), uuid4(), uuid4()
        booking_repo.get_by_id.return_value = _make_booking(pid, bid)
        handyman_repo.get_by_id.return_value = MagicMock(provider_id=uuid4())  # another provider
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        with pytest.raises(EntityNotFoundError):
            await svc.assign_handyman(pid, bid, hid)

    @pytest.mark.asyncio
    async def test_refund_on_decline_idempotency_and_credit(self, repos):
        booking_repo, handyman_repo = repos
        pid, bid = uuid4(), uuid4()
        booking_repo.get_by_id.return_value = _make_booking(pid, bid, status="declined")
        booking_repo.has_refund_transaction.return_value = False
        booking_repo.get_escrow_amount.return_value = Decimal("500.00")
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        res = await svc.refund_on_decline(pid, bid)
        assert res["status"] == "success"
        assert res["refunded_amount"] == 500.0
        booking_repo.credit_customer_wallet_refund.assert_awaited_once()

        booking_repo.has_refund_transaction.return_value = True
        res2 = await svc.refund_on_decline(pid, bid)
        assert res2["status"] == "already_refunded"

    @pytest.mark.asyncio
    async def test_list_bookings_and_earnings_delegate_to_repo(self, repos):
        booking_repo, handyman_repo = repos
        pid = uuid4()
        booking_repo.list_for_provider.return_value = [_make_booking(pid)]
        booking_repo.get_monthly_earnings.return_value = []
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        items = await svc.list_bookings(pid, is_upcoming=True, limit=10, offset=0)
        assert len(items) == 1
        booking_repo.list_for_provider.assert_awaited_once_with(
            provider_id=pid,
            status=None,
            is_upcoming=True,
            is_completed=False,
            include_archived=False,
            limit=10,
            offset=0,
        )

        earnings = await svc.get_monthly_earnings(pid, year=2026)
        assert earnings == []
        booking_repo.get_monthly_earnings.assert_awaited_once_with(
            provider_id=pid,
            year=2026,
            include_archived=False,
        )

    @pytest.mark.asyncio
    async def test_hold_and_service_proof_updates(self, repos):
        booking_repo, handyman_repo = repos
        pid, bid = uuid4(), uuid4()
        booking_repo.get_by_id.return_value = _make_booking(pid, bid, status="on_going")
        booking_repo.update_booking_fields.return_value = _make_booking(pid, bid, status="hold")
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        held = await svc.transition_status(pid, bid, "hold", reason="Break")
        assert held.status == "hold"

        proof = {"before": ["a.jpg"], "after": ["b.jpg"]}
        await svc.update_service_proof(pid, bid, proof)
        assert booking_repo.update_booking_fields.call_args.args[1]["service_proof"] == proof

    @pytest.mark.asyncio
    async def test_full_transition_flow_with_hold_extra_payment_and_approval(self, repos):
        booking_repo, handyman_repo = repos
        pid, bid = uuid4(), uuid4()
        svc = ProviderBookingsService(booking_repo, handyman_repo)

        transitions = [
            ("pending", "accepted"),
            ("accepted", "in_progress"),
            ("in_progress", "hold"),
            ("hold", "pending_extra_payment"),
            ("pending_extra_payment", "pending_approval"),
            ("pending_approval", "completed"),
        ]
        for current, target in transitions:
            bk = _make_booking(pid, bid, status=current, otp="123456")
            if current == "hold":
                bk.hold_time = [{"held_at": datetime.now(timezone.utc).isoformat(), "reason": "Parts"}]
            booking_repo.get_by_id.return_value = bk
            booking_repo.update_booking_fields.return_value = _make_booking(pid, bid, status=target)

            res = await svc.transition_status(
                pid,
                bid,
                target,
                otp="123456" if target == "completed" else None,
            )
            assert res.status == target

        # Direct pending_extra_payment -> completed and back to in_progress are also allowed
        for target in ("completed", "in_progress"):
            booking_repo.get_by_id.return_value = _make_booking(
                pid, bid, status="pending_extra_payment", otp="123456"
            )
            booking_repo.update_booking_fields.return_value = _make_booking(pid, bid, status=target)
            res = await svc.transition_status(
                pid,
                bid,
                target,
                otp="123456" if target == "completed" else None,
            )
            assert res.status == target

        # Invalid backward jump from pending_approval -> in_progress fails
        booking_repo.get_by_id.return_value = _make_booking(pid, bid, status="pending_approval")
        with pytest.raises(StateTransitionError):
            await svc.transition_status(pid, bid, "in_progress")
