"""Unit tests for booking lifecycle, payment, offer, and recurring notifications."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.security.deps import AuthContext
from app.core.services import ledger
from app.core.services.booking_notifications import notify_booking_event
from app.core.services.customer.customer_bookings_service import CustomerBookingsService
from app.core.services.mobile_booking_service import MobileBookingService
from app.core.services.payment_service.booking_payments import BookingPaymentService
from app.core.services.payment_service.booking_settlement import BookingSettlementService
from app.core.services.provider.provider_bookings_service import ProviderBookingsService
from app.core.services.provider.provider_offers_service import ProviderOffersService
from app.core.services.recurring_booking_service import RecurringBookingService
from app.domain.booking import BookingDomain
from app.domain.catalog import ServiceDomain
from app.domain.offer import ServiceOfferDomain
from app.domain.provider import ProviderDomain


def _make_notif_service() -> MagicMock:
    svc = MagicMock()
    svc.notify_user = AsyncMock()
    return svc


@pytest.mark.asyncio
async def test_notify_booking_event_swallows_exceptions_and_skips_empty_recipient():
    notif = _make_notif_service()
    bid = uuid4()

    await notify_booking_event(
        notif,
        booking_id=bid,
        recipient_role="customer",
        notif_type="booking_created",
        title="t",
        body="b",
    )
    notif.notify_user.assert_not_awaited()

    notif.notify_user.side_effect = RuntimeError("boom")
    await notify_booking_event(
        notif,
        booking_id=bid,
        customer_id=uuid4(),
        recipient_role="customer",
        notif_type="booking_created",
        title="t",
        body="b",
    )
    notif.notify_user.assert_awaited_once()


@pytest.mark.asyncio
async def test_customer_bookings_notifications():
    cid, pid, sid, bid = uuid4(), uuid4(), uuid4(), uuid4()
    cust_uid, prov_uid = uuid4(), uuid4()
    notif = _make_notif_service()

    booking_repo = MagicMock()
    booking_repo.session = MagicMock()
    booking_repo.upsert_booking = AsyncMock(
        side_effect=[
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                service_id=sid,
                service_name="AC Cleaning",
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                status="pending",
                post_job=False,
                post_job_payment=False,
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                service_id=sid,
                service_name="AC Cleaning",
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                status="pending",
                post_job=True,
                post_job_payment=True,
            ),
        ]
    )
    booking_repo.get_by_id = AsyncMock(
        return_value=BookingDomain(
            id=bid,
            provider_id=pid,
            customer_id=cid,
            service_id=sid,
            service_name="AC Cleaning",
            status="pending",
        )
    )
    booking_repo.update_booking_fields = AsyncMock(
        side_effect=[
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                service_name="AC Cleaning",
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                status="cancelled",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                service_name="AC Cleaning",
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                status="completed",
            ),
        ]
    )
    booking_repo.cancel_pending_offers = AsyncMock(return_value=0)

    service_repo = MagicMock()
    service_repo.get_by_id = AsyncMock(
        return_value=ServiceDomain(
            id=sid,
            provider_id=pid,
            service_name="AC Cleaning",
            price=250.0,
            active=True,
            status=True,
            approved=True,
            is_archived=False,
        )
    )
    coupon_repo = MagicMock()
    coupon_repo.get_by_code = AsyncMock(return_value=None)
    tax_repo = MagicMock()
    tax_repo.list_all_taxes = AsyncMock(return_value=[])
    provider_repo = MagicMock()
    provider_repo.get_by_id = AsyncMock(
        return_value=ProviderDomain(id=pid, user_id=prov_uid, active=True, activation_paid=True)
    )

    svc = CustomerBookingsService(
        booking_repo=booking_repo,
        service_repo=service_repo,
        coupon_repo=coupon_repo,
        tax_repo=tax_repo,
        provider_repo=provider_repo,
        notification_service=notif,
    )

    # Prepaid booking creation does NOT notify provider until payment completes
    await svc.create_booking(
        cid,
        {
            "service_id": sid,
            "booking_date": datetime.now(timezone.utc) + timedelta(hours=2),
            "booking_address": {"city": "Addis Ababa"},
        },
    )
    assert notif.notify_user.await_count == 0

    # Post-job booking creation DOES notify provider immediately
    await svc.create_booking(
        cid,
        {
            "service_id": sid,
            "booking_date": datetime.now(timezone.utc) + timedelta(hours=2),
            "booking_address": {"city": "Addis Ababa"},
            "post_job": True,
        },
    )
    await svc.cancel_booking(cid, bid, reason="Changed plans")
    booking_repo.get_by_id.return_value = BookingDomain(
        id=bid, provider_id=pid, customer_id=cid, service_name="AC Cleaning", status="on_going"
    )
    await svc.complete_booking(cid, bid)

    assert notif.notify_user.await_count == 3
    calls = [c.kwargs for c in notif.notify_user.await_args_list]
    assert [c["notif_type"] for c in calls] == [
        "booking_created",
        "booking_cancelled",
        "booking_completed",
    ]
    assert all(c["recipient_role"] == "provider" and c["provider_id"] == pid for c in calls)
    assert "Changed plans" in calls[1]["body"]


@pytest.mark.asyncio
async def test_provider_bookings_notifications():
    pid, cid, hid, bid = uuid4(), uuid4(), uuid4(), uuid4()
    cust_uid, prov_uid, hm_uid = uuid4(), uuid4(), uuid4()
    notif = _make_notif_service()

    booking_repo = MagicMock()
    booking_repo.session = MagicMock()
    booking_repo.get_by_id = AsyncMock(
        side_effect=[
            BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Plumbing", status="pending"),
            BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Plumbing", status="pending"),
            BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Plumbing", status="accepted"),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Plumbing",
                status="declined",
                payment_completed=True,
                total_amount=300.0,
            ),
        ]
    )
    booking_repo.update_booking_fields = AsyncMock(
        side_effect=[
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Plumbing",
                status="accepted",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Plumbing",
                status="declined",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                handyman_id=hid,
                service_name="Plumbing",
                status="accepted",
            ),
        ]
    )
    booking_repo.has_refund_transaction = AsyncMock(return_value=False)
    booking_repo.get_escrow_amount = AsyncMock(return_value=Decimal("300.00"))
    booking_repo.credit_customer_wallet_refund = AsyncMock()

    handyman_repo = MagicMock()
    handyman_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(
            id=hid, provider_id=pid, user_id=hm_uid, first_name="Abebe", last_name="Kebede"
        )
    )

    svc = ProviderBookingsService(booking_repo, handyman_repo, notification_service=notif)

    await svc.accept_booking(pid, bid)
    await svc.decline_booking(pid, bid, reason="Unavailable")
    await svc.assign_handyman(pid, bid, hid)
    await svc.refund_on_decline(pid, bid)

    calls = [c.kwargs for c in notif.notify_user.await_args_list]
    assert [(c["notif_type"], c["recipient_role"]) for c in calls] == [
        ("booking_accepted", "customer"),
        ("booking_declined", "customer"),
        ("booking_handyman_assigned", "handyman"),
        ("booking_handyman_assigned", "customer"),
        ("booking_refunded", "customer"),
    ]
    assert calls[2]["handyman_id"] == hid
    assert calls[2]["user_id"] == hm_uid
    assert "Unavailable" in calls[1]["body"]


@pytest.mark.asyncio
async def test_mobile_booking_and_offer_notifications():
    pid, cid, bid, oid = uuid4(), uuid4(), uuid4(), uuid4()
    actor_uid = uuid4()
    notif = _make_notif_service()

    booking_repo = AsyncMock()
    booking_repo.upsert_booking.side_effect = [
        BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Painting", post_job=False),
        BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Painting", post_job=True),
        BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Painting"),
        BookingDomain(id=bid, provider_id=pid, customer_id=cid, service_name="Custom Offer"),
    ]
    mobile_svc = MobileBookingService(
        booking_repo=booking_repo,
        customer_repo=AsyncMock(),
        provider_repo=AsyncMock(),
        notification_service=notif,
    )
    # Prepaid create -> no provider notification on create
    await mobile_svc.create_or_update_booking(
        actor_user_id=actor_uid,
        actor_role="customer",
        payload={"provider_id": pid, "service_name": "Painting"},
        actor_customer_id=cid,
    )
    assert notif.notify_user.await_count == 0

    # Post-job create -> notifies provider immediately
    await mobile_svc.create_or_update_booking(
        actor_user_id=actor_uid,
        actor_role="customer",
        payload={"provider_id": pid, "service_name": "Painting", "post_job": True},
        actor_customer_id=cid,
    )
    await mobile_svc.create_or_update_booking(
        actor_user_id=actor_uid,
        actor_role="provider",
        payload={"id": bid, "provider_id": pid, "customer_id": cid, "service_name": "Painting"},
        actor_provider_id=pid,
    )

    offer_repo = AsyncMock()
    offer_repo.get_by_id_for_update.return_value = ServiceOfferDomain(
        id=oid,
        provider_id=str(pid),
        customer_id=str(cid),
        service_id=str(uuid4()),
        offered_price=400.0,
        service_description="Custom Offer",
        status="pending",
        booking_id=None,
    )
    offers_svc = ProviderOffersService(
        offer_repo=offer_repo, booking_repo=booking_repo, notification_service=notif
    )
    await offers_svc.accept_and_book(oid, pid)

    calls = [c.kwargs for c in notif.notify_user.await_args_list]
    assert [(c["notif_type"], c["recipient_role"]) for c in calls] == [
        ("booking_created", "provider"),
        ("booking_updated", "customer"),
        ("booking_accepted", "customer"),
    ]


@pytest.mark.asyncio
async def test_payment_and_settlement_notifications():
    pid, cid, bid = uuid4(), uuid4(), uuid4()
    ctx = AuthContext(user_id=uuid4(), email="c@example.com", roles=["customer"], customer_id=cid)
    booking = SimpleNamespace(
        id=bid,
        provider_id=pid,
        customer_id=cid,
        service_name="Deep Clean",
        total_amount=Decimal("200.00"),
        sub_total=Decimal("200.00"),
        price=Decimal("200.00"),
        quantity=1,
        tax_list=[],
        discount=None,
        extra_charge_amount=None,
        extra_charge_gst=None,
        payment_completed=False,
        payment_status="pending_payment",
        payment_type="chapa",
        status="accepted",
        admin_commission=None,
        next_cycle_due=False,
    )

    # 1. Gateway payment
    pay_notif = _make_notif_service()
    booking_repo = MagicMock()
    booking_repo.flush_changes = AsyncMock()
    payment_repo = MagicMock()
    payment_repo.get_by_provider_ref = AsyncMock(return_value=None)
    payment_repo.sum_completed_for_booking = AsyncMock(return_value=Decimal("0"))
    payment_repo.create_completed = AsyncMock(return_value=SimpleNamespace(id=uuid4()))
    payment_repo.cancel_other_pending_for_booking = AsyncMock()

    pay_svc = BookingPaymentService(
        MagicMock(),
        booking_repo=booking_repo,
        payment_repo=payment_repo,
        customer_repo=MagicMock(),
        notification_service=pay_notif,
    )
    await pay_svc.apply_booking_payment(
        booking=booking,
        customer_id=cid,
        tx_ref="bkg-test-init-1",
        paid_amount=Decimal("200.00"),
        payment_method="chapa",
        provider="chapa",
    )
    pay_calls = [c.kwargs for c in pay_notif.notify_user.await_args_list]
    assert [(c["notif_type"], c["recipient_role"]) for c in pay_calls] == [
        ("booking_created", "provider"),
        ("booking_payment_confirmed", "customer"),
    ]
    assert "200.00 ETB" in pay_calls[0]["body"]

    # 1b. Post-job payment completion sends booking_payment_received (not duplicate booking_created)
    post_job_notif = _make_notif_service()
    post_job_booking = SimpleNamespace(
        **{
            **booking.__dict__,
            "payment_completed": False,
            "payment_status": "pending_payment",
            "post_job": True,
            "post_job_payment": True,
        }
    )
    post_pay_svc = BookingPaymentService(
        MagicMock(),
        booking_repo=booking_repo,
        payment_repo=payment_repo,
        customer_repo=MagicMock(),
        notification_service=post_job_notif,
    )
    await post_pay_svc.apply_booking_payment(
        booking=post_job_booking,
        customer_id=cid,
        tx_ref="bkg-test-post-1",
        paid_amount=Decimal("200.00"),
        payment_method="chapa",
        provider="chapa",
    )
    post_calls = [c.kwargs for c in post_job_notif.notify_user.await_args_list]
    assert [(c["notif_type"], c["recipient_role"]) for c in post_calls] == [
        ("booking_payment_received", "provider"),
        ("booking_payment_confirmed", "customer"),
    ]

    # 2. Completion payout & refund settlement
    settle_notif = _make_notif_service()
    s_booking_repo = MagicMock()
    s_booking_repo.get_booking_entity = AsyncMock(return_value=booking)
    s_booking_repo.flush_changes = AsyncMock()
    s_payment_repo = MagicMock()
    s_payment_repo.sum_completed_for_booking = AsyncMock(return_value=Decimal("200.00"))
    s_payment_repo.cancel_completed_for_booking = AsyncMock()
    s_cust_repo = MagicMock()
    s_cust_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(id=cid, user_id=ctx.user_id))
    s_prov_repo = MagicMock()
    s_prov_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(id=pid, user_id=uuid4()))
    s_settings_repo = MagicMock()
    s_settings_repo.get_by_id = AsyncMock(return_value=None)

    settle_svc = BookingSettlementService(
        MagicMock(),
        booking_repo=s_booking_repo,
        payment_repo=s_payment_repo,
        customer_repo=s_cust_repo,
        provider_repo=s_prov_repo,
        app_settings_repo=s_settings_repo,
        notification_service=settle_notif,
    )

    prov_ctx = AuthContext(user_id=uuid4(), email="p@example.com", roles=["provider"], provider_id=pid)
    with patch.object(ledger, "find_existing", AsyncMock(return_value=None)), patch.object(
        ledger,
        "apply_ledger",
        AsyncMock(return_value=(SimpleNamespace(id=uuid4(), amount="200.00"), True)),
    ):
        await settle_svc.complete_payout(ctx=prov_ctx, booking_id=bid)
        booking.status = "declined"
        booking.payment_completed = True
        await settle_svc.refund_booking(ctx=ctx, booking_id=bid)

    settle_calls = [c.kwargs for c in settle_notif.notify_user.await_args_list]
    assert [(c["notif_type"], c["recipient_role"]) for c in settle_calls] == [
        ("booking_payout_credited", "provider"),
        ("booking_completed", "customer"),
        ("booking_refunded", "customer"),
    ]


@pytest.mark.asyncio
async def test_recurring_booking_scan_notifies_flagged_customers():
    bid, cid = uuid4(), uuid4()
    notif = _make_notif_service()
    res_mock = MagicMock()
    res_mock.all.return_value = [(bid, cid, "Weekly Cleaning")]

    session = MagicMock()
    session.execute = AsyncMock(return_value=res_mock)
    session.commit = AsyncMock()

    svc = RecurringBookingService(session=session, notification_service=notif)
    count = await svc.scan_and_notify_due_cycles()

    assert count == 1
    notif.notify_user.assert_awaited_once()
    kw = notif.notify_user.await_args.kwargs
    assert kw["notif_type"] == "booking_recurring_due"
    assert kw["customer_id"] == cid
    assert kw["booking_id"] == bid
    assert kw["send_sms"] is True


@pytest.mark.asyncio
async def test_provider_start_drive_on_the_way_and_rejected_send_sms_notifications():
    pid, cid, bid = uuid4(), uuid4(), uuid4()
    cust_uid, prov_uid = uuid4(), uuid4()
    notif = _make_notif_service()

    booking_repo = MagicMock()
    booking_repo.session = MagicMock()
    booking_repo.get_by_id = AsyncMock(
        side_effect=[
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Electrical Fix",
                status="accepted",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Electrical Fix",
                status="on_the_way",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Electrical Fix",
                status="pending",
            ),
        ]
    )
    booking_repo.update_booking_fields = AsyncMock(
        side_effect=[
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Electrical Fix",
                status="on_the_way",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Electrical Fix",
                status="on_going",
            ),
            BookingDomain(
                id=bid,
                provider_id=pid,
                customer_id=cid,
                customer_user_id=cust_uid,
                provider_user_id=prov_uid,
                service_name="Electrical Fix",
                status="rejected",
            ),
        ]
    )

    svc = ProviderBookingsService(booking_repo, MagicMock(), notification_service=notif)

    await svc.transition_status(pid, bid, "on_the_way")
    await svc.transition_status(pid, bid, "on_going")
    await svc.transition_status(pid, bid, "rejected", reason="Out of area")

    calls = [c.kwargs for c in notif.notify_user.await_args_list]
    assert [c["notif_type"] for c in calls] == [
        "booking_on_the_way",
        "booking_on_going",
        "booking_rejected",
    ]
    assert all(c["send_sms"] is True for c in calls)
    assert "Out of area" in calls[2]["body"]


@pytest.mark.asyncio
async def test_notification_repo_get_user_phones_resolves_and_normalizes():
    from app.persistence.repositories.notification_repo import NotificationRepository

    cid, pid, uid = uuid4(), uuid4(), uuid4()

    cust_res = MagicMock()
    cust_res.scalars.return_value.all.return_value = ["0911223344", "+251911223344"]
    prov_res = MagicMock()
    prov_res.scalars.return_value.all.return_value = ["922334455"]
    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = "0933445566"

    session = MagicMock()
    session.execute = AsyncMock(side_effect=[cust_res, prov_res])
    repo = NotificationRepository(session)

    phones = await repo.get_user_phones(customer_id=cid, provider_id=pid)
    assert phones == ["+251911223344", "+251922334455"]

    # Fallback to User.phone when only user_id is given and profiles have no phone
    empty_res = MagicMock()
    empty_res.scalars.return_value.all.return_value = []
    session2 = MagicMock()
    session2.execute = AsyncMock(side_effect=[empty_res, empty_res, empty_res, user_res])
    repo2 = NotificationRepository(session2)

    fallback_phones = await repo2.get_user_phones(user_id=uid)
    assert fallback_phones == ["+251933445566"]
