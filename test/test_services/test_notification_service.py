from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.services.notification_service import NotificationService
from app.domain.exceptions import EntityNotFoundError
from app.domain.notification import NotificationDomain


@pytest.fixture
def mock_notif_repo():
    return AsyncMock()


@pytest.fixture
def mock_realtime():
    return SimpleNamespace(send_to_user=AsyncMock(return_value=1))


@pytest.fixture
def mock_fcm():
    return SimpleNamespace(
        send_to_token=AsyncMock(return_value={"sent": True}),
        send_multicast=AsyncMock(return_value=1),
    )


@pytest.fixture
def notif_service(mock_notif_repo, mock_realtime, mock_fcm):
    return NotificationService(mock_notif_repo, realtime=mock_realtime, fcm_service=mock_fcm)


@pytest.mark.asyncio
async def test_list_notifications(notif_service, mock_notif_repo):
    actor_id = uuid4()
    mock_notif_repo.list_for_actor.return_value = [
        NotificationDomain(
            id=uuid4(),
            title="Booking Confirmed",
            body="Your booking is confirmed",
            type="booking",
            is_read=False,
            recipient_role="customer",
            created_at=datetime.now(timezone.utc),
        )
    ]

    res = await notif_service.list_notifications(actor_id=actor_id, limit=20, offset=0)
    assert len(res) == 1
    assert res[0].title == "Booking Confirmed"
    mock_notif_repo.list_for_actor.assert_awaited_once_with(
        actor_id=actor_id, user_id=None, role=None, limit=20, offset=0
    )


@pytest.mark.asyncio
async def test_create_notification(notif_service, mock_notif_repo):
    nid = uuid4()
    mock_notif_repo.create_notification.return_value = NotificationDomain(
        id=nid,
        title="New Message",
        body="You have a new message",
        type="chat",
        is_read=False,
        recipient_role="customer",
        created_at=datetime.now(timezone.utc),
    )

    created = await notif_service.create_notification({"title": "New Message"})
    assert created.id == nid
    assert created.type == "chat"
    mock_notif_repo.create_notification.assert_awaited_once_with({"title": "New Message"})


@pytest.mark.asyncio
async def test_mark_read_success(notif_service, mock_notif_repo):
    nid = uuid4()
    mock_notif_repo.mark_as_read.return_value = True

    marked = await notif_service.mark_read(nid)
    assert marked is True
    mock_notif_repo.mark_as_read.assert_awaited_once_with(nid)


@pytest.mark.asyncio
async def test_mark_read_not_found(notif_service, mock_notif_repo):
    nid = uuid4()
    mock_notif_repo.mark_as_read.return_value = False

    with pytest.raises(EntityNotFoundError):
        await notif_service.mark_read(nid)


@pytest.mark.asyncio
async def test_mark_ids_read(notif_service, mock_notif_repo):
    actor_id = uuid4()
    ids = [uuid4(), uuid4()]
    mock_notif_repo.mark_ids_read.return_value = 2

    cnt = await notif_service.mark_ids_read(actor_id=actor_id, ids=ids)
    assert cnt == 2
    mock_notif_repo.mark_ids_read.assert_awaited_once_with(
        actor_id=actor_id, ids=ids, user_id=None, role=None
    )


@pytest.mark.asyncio
async def test_mark_all_read(notif_service, mock_notif_repo):
    actor_id = uuid4()
    mock_notif_repo.mark_all_read.return_value = 5

    cnt = await notif_service.mark_all_read(actor_id=actor_id)
    assert cnt == 5
    mock_notif_repo.mark_all_read.assert_awaited_once_with(
        actor_id=actor_id, user_id=None, role=None
    )


@pytest.mark.asyncio
async def test_delete_notifications(notif_service, mock_notif_repo):
    actor_id = uuid4()
    ids = [uuid4()]
    mock_notif_repo.delete_owned.return_value = 1

    cnt = await notif_service.delete_notifications(actor_id=actor_id, ids=ids)
    assert cnt == 1
    mock_notif_repo.delete_owned.assert_awaited_once_with(
        actor_id=actor_id, ids=ids, user_id=None, role=None
    )


@pytest.mark.asyncio
async def test_get_unread_count(notif_service, mock_notif_repo):
    actor_id = uuid4()
    mock_notif_repo.count_unread.return_value = 3

    cnt = await notif_service.get_unread_count(actor_id=actor_id)
    assert cnt == 3
    mock_notif_repo.count_unread.assert_awaited_once_with(
        actor_id=actor_id, user_id=None, role=None
    )


@pytest.mark.asyncio
async def test_send_push_notification_no_token(notif_service):
    res = await notif_service.send_push_notification(
        fcm_token=None,
        title="Test",
        body="Body",
    )
    assert res is False


@pytest.mark.asyncio
async def test_notify_user_dispatches_sms_when_enabled_and_swallows_errors(
    mock_notif_repo, mock_realtime, mock_fcm
):
    sms_provider = SimpleNamespace(send_sms=AsyncMock(return_value=True))
    svc = NotificationService(
        mock_notif_repo,
        realtime=mock_realtime,
        fcm_service=mock_fcm,
        sms_provider=sms_provider,
    )
    cid = uuid4()
    bid = uuid4()
    mock_notif_repo.get_user_fcm_tokens.return_value = []
    mock_notif_repo.get_user_phones.return_value = ["+251911223344"]
    mock_notif_repo.create_notification.return_value = NotificationDomain(
        id=uuid4(),
        customer_id=cid,
        booking_id=bid,
        title="Provider On The Way",
        body="Your provider is on the way for Plumbing.",
        type="booking_on_the_way",
        is_read=False,
        recipient_role="customer",
        created_at=datetime.now(timezone.utc),
    )

    # send_sms=False does not dispatch SMS
    await svc.notify_user(
        customer_id=cid,
        booking_id=bid,
        recipient_role="customer",
        notif_type="booking_on_the_way",
        title="Provider On The Way",
        body="Your provider is on the way for Plumbing.",
        send_sms=False,
    )
    sms_provider.send_sms.assert_not_awaited()

    # send_sms=True dispatches SMS
    await svc.notify_user(
        customer_id=cid,
        booking_id=bid,
        recipient_role="customer",
        notif_type="booking_on_the_way",
        title="Provider On The Way",
        body="Your provider is on the way for Plumbing.",
        send_sms=True,
    )
    sms_provider.send_sms.assert_awaited_once_with(
        "+251911223344",
        "Zemen Service - Provider On The Way: Your provider is on the way for Plumbing.",
    )

    # SMS failure must not raise
    sms_provider.send_sms.side_effect = RuntimeError("gateway down")
    res = await svc.notify_user(
        customer_id=cid,
        booking_id=bid,
        recipient_role="customer",
        notif_type="booking_on_the_way",
        title="Provider On The Way",
        body="Your provider is on the way for Plumbing.",
        send_sms=True,
    )
    assert res.type == "booking_on_the_way"
