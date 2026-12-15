"""Unit tests for Chat, Notification, and Review repositories."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.persistence.repositories.chat_repo import ChatRepository, _ordered_pair
from app.persistence.repositories.notification_repo import NotificationRepository
from app.persistence.repositories.review_repo import ReviewRepository
from app.persistence.sqlalchemy.models.social import ChatMessage, Notification, ReviewCustomer
from .conftest import RepoMockSession


def test_chat_repo_ordered_pair_deterministic():
    u1 = uuid4()
    u2 = uuid4()
    assert _ordered_pair(u1, u2) == _ordered_pair(u2, u1)


def test_chat_repo_to_domain():
    now = datetime.now(timezone.utc)
    msg_id = uuid4()
    conv_id = uuid4()
    sender_id = uuid4()
    receiver_id = uuid4()
    msg_entity = ChatMessage(
        id=msg_id,
        conversation_id=conv_id,
        sender_id=sender_id,
        client_message_id="c_123",
        message_type="image",
        body="Hello",
        media_url="https://img.com/a.png",
        read_at=now,
        created_at=now,
        updated_at=now,
    )
    session = RepoMockSession()
    repo = ChatRepository(session)  # type: ignore[arg-type]

    domain = repo.to_message_domain(msg_entity, receiver_id=receiver_id)
    assert domain.id == msg_id
    assert domain.chat_id == str(msg_id)
    assert domain.conversation_id == conv_id
    assert domain.sender_id == sender_id
    assert domain.receiver_id == receiver_id
    assert domain.client_message_id == "c_123"
    assert domain.message == "Hello"
    assert domain.body == "Hello"
    assert domain.media_url == "https://img.com/a.png"
    assert domain.seen is True
    assert domain.type == "image"


def test_notification_repo_to_domain_and_filter():
    nid = uuid4()
    uid = uuid4()
    cust_id = uuid4()
    prov_id = uuid4()
    now = datetime.now(timezone.utc)

    notif_entity = Notification(
        id=nid,
        user_id=uid,
        title="Accepted",
        body="Your booking was accepted",
        type="booking",
        is_read=False,
        recipient_role="customer",
        created_at=now,
        customer_id=cust_id,
        provider_id=prov_id,
    )

    session = RepoMockSession()
    repo = NotificationRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(notif_entity)
    assert domain.id == nid
    assert domain.user_id == uid
    assert domain.title == "Accepted"
    assert domain.body == "Your booking was accepted"
    assert domain.description == "Your booking was accepted"
    assert domain.customer_id == cust_id
    assert domain.provider_id == prov_id

    # Filter generation with list of UUIDs
    clause = repo._actor_filter([cust_id, prov_id], user_id=uid)
    assert clause is not None

    # Empty filter returns None
    assert repo._actor_filter([]) is None


def test_review_repo_to_domain():
    rid = uuid4()
    cid = uuid4()
    sid = uuid4()
    now = datetime.now(timezone.utc)

    rc_entity = ReviewCustomer(
        id=rid,
        comment="Great experience",
        rating="4.5",
        customer_id=cid,
        service_id=sid,
        date=now,
    )

    session = RepoMockSession()
    repo = ReviewRepository(session)  # type: ignore[arg-type]

    domain = repo.to_domain(
        rc_entity,
        customer_name="Almaz Ayana",
        customer_image="https://img.com/profile.jpg",
    )
    assert domain.id == rid
    assert domain.comment == "Great experience"
    assert domain.rating == 4.5
    assert domain.customer_name == "Almaz Ayana"
    assert domain.customer_image == "https://img.com/profile.jpg"
