"""Unit tests for Option 1 role-scoped auth and Supabase user splitting/dedup."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest

from app.core.auth.hashing import hash_password, verify_password
from app.core.services.auth_service import AuthService
from app.domain.auth import CustomerSignupDomain, ProviderSignupDomain, UserCredentialsDomain
from app.domain.exceptions import EntityConflictError, ValidationError
from scripts.migrate_from_supabase import MigrationContext, _build_role_scoped_users


def test_build_role_scoped_users_splits_shared_and_deduplicates() -> None:
    now = datetime.now(timezone.utc)
    shared_uid = uuid4()
    cust_only_uid = uuid4()
    cust_dup_uid = uuid4()
    prov_only_uid = uuid4()
    orphan_uid = uuid4()

    raw_users = [
        {
            "id": shared_uid,
            "email": "Shared@Example.com ",
            "phone": "0911223344",
            "hashed_password": "hash_shared",
            "is_active": True,
            "last_sign_in_at": now,
            "created_at": now,
            "deleted_at": None,
        },
        {
            "id": cust_only_uid,
            "email": None,
            "phone": None,
            "hashed_password": "hash_cust1",
            "is_active": True,
            "last_sign_in_at": now,
            "created_at": now,
            "deleted_at": None,
        },
        {
            "id": cust_dup_uid,
            "email": "dup@example.com",
            "phone": "+251922334455",
            "hashed_password": None,
            "is_active": True,
            "last_sign_in_at": None,
            "created_at": now,
            "deleted_at": None,
        },
        {
            "id": prov_only_uid,
            "email": "prov@example.com",
            "phone": "+251933445566",
            "hashed_password": "hash_prov",
            "is_active": True,
            "last_sign_in_at": now,
            "created_at": now,
            "deleted_at": None,
        },
        {
            "id": orphan_uid,
            "email": "orphan@example.com",
            "phone": "+251944556677",
            "hashed_password": "hash_orphan",
            "is_active": True,
            "last_sign_in_at": now,
            "created_at": now,
            "deleted_at": None,
        },
    ]

    customer_contacts = {
        shared_uid: ("shared@example.com", "+251911223344"),
        cust_only_uid: ("dup@example.com", "+251922334455"),
        cust_dup_uid: ("dup@example.com", "+251922334455"),
    }
    provider_contacts = {
        shared_uid: ("shared@example.com", "+251911223344"),
        prov_only_uid: ("prov@example.com", "+251933445566"),
    }

    ctx = MigrationContext()
    users, stats = _build_role_scoped_users(
        raw_users=raw_users,
        customer_contacts=customer_contacts,
        provider_contacts=provider_contacts,
        orphan_auth_policy="skip",
        ctx=ctx,
    )

    assert stats["split_shared"] == 1
    assert stats["customer_only"] == 2
    assert stats["provider_only"] == 1
    assert stats["orphans_skipped"] == 1
    assert stats["duplicates_merged"] == 1
    assert len(users) == 4

    expected_split_prov_id = uuid5(NAMESPACE_URL, f"zemen:provider:{shared_uid}")
    assert ctx.provider_user_id_remap[shared_uid] == expected_split_prov_id
    assert ctx.customer_user_id_remap[cust_dup_uid] == cust_only_uid

    roles_by_id = {u["id"]: u["role"] for u in users}
    assert roles_by_id[shared_uid] == "customer"
    assert roles_by_id[expected_split_prov_id] == "provider"
    assert roles_by_id[cust_only_uid] == "customer"
    assert roles_by_id[prov_only_uid] == "provider"


@pytest.mark.asyncio
async def test_signup_allows_same_email_and_phone_for_customer_and_provider_with_different_passwords() -> None:
    created_users: list[UserCredentialsDomain] = []

    auth_repo = MagicMock()
    auth_repo.get_by_email = AsyncMock(
        side_effect=lambda email, role=None: next(
            (u for u in created_users if u.email == email.lower() and (role is None or u.role == role)),
            None,
        )
    )
    auth_repo.get_by_phone = AsyncMock(
        side_effect=lambda phone, role=None: next(
            (u for u in created_users if u.phone == phone and (role is None or u.role == role)),
            None,
        )
    )
    auth_repo.create_user = AsyncMock(side_effect=lambda u: created_users.append(u) or u)
    auth_repo.store_refresh_token = AsyncMock()

    customer_repo = MagicMock()
    customer_repo.create_customer = AsyncMock()
    provider_repo = MagicMock()
    provider_repo.create_provider = AsyncMock()
    handyman_repo = MagicMock()

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=customer_repo,
        provider_repo=provider_repo,
        handyman_repo=handyman_repo,
        sms_provider=MagicMock(),
        otp_engine=MagicMock(),
    )

    cust_session = await service.signup_customer(
        CustomerSignupDomain(
            email="same@example.com",
            password="customer-password-1",
            first_name="Abebe",
            last_name="Kebede",
            phone="0911223344",
        )
    )
    prov_session = await service.signup_provider(
        ProviderSignupDomain(
            email="same@example.com",
            password="provider-password-2",
            first_name="Abebe",
            last_name="Kebede",
            phone="0911223344",
        )
    )

    assert len(created_users) == 2
    assert created_users[0].role == "customer"
    assert created_users[1].role == "provider"
    assert created_users[0].id != created_users[1].id
    assert verify_password("customer-password-1", created_users[0].hashed_password or "")
    assert verify_password("provider-password-2", created_users[1].hashed_password or "")
    assert cust_session.roles == ["customer"]
    assert prov_session.roles == ["provider"]

    # Duplicate same-role signup must still be rejected
    with pytest.raises(EntityConflictError):
        await service.signup_customer(
            CustomerSignupDomain(
                email="same@example.com",
                password="another-password",
                first_name="Abebe",
                last_name="Kebede",
                phone="0911223344",
            )
        )


@pytest.mark.asyncio
async def test_reset_password_by_phone_requires_role_when_ambiguous() -> None:
    user_cust = UserCredentialsDomain(
        id=uuid4(), role="customer", phone="+251911223344", hashed_password=hash_password("old1")
    )
    user_prov = UserCredentialsDomain(
        id=uuid4(), role="provider", phone="+251911223344", hashed_password=hash_password("old2")
    )

    auth_repo = MagicMock()
    auth_repo.list_by_phone = AsyncMock(
        side_effect=lambda phone, role=None: [
            u for u in (user_cust, user_prov) if role is None or u.role == role
        ]
    )
    auth_repo.update_password = AsyncMock(return_value=True)
    auth_repo.revoke_refresh_tokens = AsyncMock()

    otp_engine = MagicMock()
    otp_engine.verify_otp = MagicMock(return_value=True)

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=MagicMock(),
        provider_repo=MagicMock(),
        handyman_repo=MagicMock(),
        sms_provider=MagicMock(),
        otp_engine=otp_engine,
    )

    with pytest.raises(ValidationError):
        await service.reset_password_by_phone(
            phone="0911223344", code="123456", new_password="new-password", role=None
        )

    assert await service.reset_password_by_phone(
        phone="0911223344", code="123456", new_password="new-password", role="provider"
    )
    auth_repo.update_password.assert_called_once()
    assert auth_repo.update_password.call_args.args[0] == user_prov.id
