"""Unit tests for Option 1 role-scoped auth and Supabase user splitting/dedup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest

from app.core.auth.hashing import hash_password, verify_password
from app.core.auth.jwt import hash_refresh_token
from app.core.services.auth_service import AuthService
from app.core.sms.provider import MockSMSProvider
from app.core.utils.phone import normalize_ethiopian_phone
from app.domain.auth import CustomerSignupDomain, ProviderSignupDomain, UserCredentialsDomain
from app.domain.exceptions import (
    AccountInactiveError,
    EntityConflictError,
    InvalidCredentialsError,
    InvalidOtpError,
    InvalidRefreshTokenError,
    RoleMismatchError,
    ValidationError,
)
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
async def test_reset_password_by_phone_is_scoped_by_role() -> None:
    user_cust = UserCredentialsDomain(
        id=uuid4(), role="customer", phone="+251911223344", hashed_password=hash_password("old1")
    )
    user_prov = UserCredentialsDomain(
        id=uuid4(), role="provider", phone="+251911223344", hashed_password=hash_password("old2")
    )

    auth_repo = MagicMock()
    auth_repo.get_by_phone = AsyncMock(
        side_effect=lambda phone, role=None: next(
            (u for u in (user_cust, user_prov) if u.role == role),
            None,
        )
    )
    auth_repo.update_password = AsyncMock(return_value=True)
    auth_repo.revoke_refresh_tokens = AsyncMock()

    sms_provider = MagicMock()
    sms_provider.verify_challenge = AsyncMock(return_value=True)

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=MagicMock(),
        provider_repo=MagicMock(),
        handyman_repo=MagicMock(),
        sms_provider=sms_provider,
    )

    assert await service.reset_password_by_phone(
        phone="0911223344", code="123456", new_password="new-password", role="provider"
    )
    auth_repo.update_password.assert_called_once()
    assert auth_repo.update_password.call_args.args[0] == user_prov.id
    auth_repo.revoke_refresh_tokens.assert_called_once_with(user_prov.id)


@pytest.mark.asyncio
async def test_login_raises_specific_custom_exceptions() -> None:
    inactive_user = UserCredentialsDomain(
        id=uuid4(),
        role="customer",
        phone="+251911223344",
        hashed_password=hash_password("secret123"),
        is_active=False,
    )
    active_customer = UserCredentialsDomain(
        id=uuid4(),
        role="customer",
        phone="+251922334455",
        hashed_password=hash_password("secret123"),
        is_active=True,
    )

    auth_repo = MagicMock()
    auth_repo.record_sign_in = AsyncMock()
    auth_repo.store_refresh_token = AsyncMock()

    customer_repo = MagicMock()
    customer_profile = MagicMock(id=uuid4(), full_name="Abebe Kebede", phone="+251922334455")
    customer_repo.get_by_user_id = AsyncMock(return_value=customer_profile)

    provider_repo = MagicMock()
    provider_repo.get_by_user_id = AsyncMock(return_value=None)

    handyman_repo = MagicMock()
    handyman_repo.get_by_user_id = AsyncMock(return_value=None)

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=customer_repo,
        provider_repo=provider_repo,
        handyman_repo=handyman_repo,
        sms_provider=MagicMock(),
    )

    # Empty identifier
    with pytest.raises(InvalidCredentialsError) as exc_empty:
        await service.login(identifier="   ", password="secret123", expected_role="customer")
    assert exc_empty.value.details["reason"] == "invalid_credentials"

    # Unknown user
    auth_repo.get_by_email_or_phone = AsyncMock(return_value=None)
    with pytest.raises(InvalidCredentialsError) as exc_missing:
        await service.login(identifier="0900000000", password="secret123", expected_role="customer")
    assert exc_missing.value.details["reason"] == "invalid_credentials"

    # Wrong password
    auth_repo.get_by_email_or_phone = AsyncMock(return_value=active_customer)
    with pytest.raises(InvalidCredentialsError):
        await service.login(identifier="0922334455", password="wrong-password", expected_role="customer")

    # Inactive account
    auth_repo.get_by_email_or_phone = AsyncMock(return_value=inactive_user)
    with pytest.raises(AccountInactiveError) as exc_inactive:
        await service.login(identifier="0911223344", password="secret123", expected_role="customer")
    assert exc_inactive.value.details["reason"] == "account_inactive"

    # Role mismatch
    auth_repo.get_by_email_or_phone = AsyncMock(return_value=active_customer)
    with pytest.raises(RoleMismatchError) as exc_role:
        await service.login(identifier="0922334455", password="secret123", expected_role="provider")
    assert exc_role.value.details["reason"] == "role_mismatch"
    assert exc_role.value.details["required_role"] == "provider"
    assert exc_role.value.details["actual_roles"] == ["customer"]


def _build_in_memory_auth_service() -> AuthService:
    """Create an AuthService backed by in-memory role-scoped stores for signup/login tests."""
    users: list[UserCredentialsDomain] = []
    customers: dict[UUID, object] = {}
    providers: dict[UUID, object] = {}

    def _find_by_email(email: str, role: str | None = None) -> UserCredentialsDomain | None:
        clean = email.strip().lower()
        return next(
            (u for u in users if u.email == clean and (role is None or u.role == role)),
            None,
        )

    def _find_by_phone(phone: str, role: str | None = None) -> UserCredentialsDomain | None:
        norm = normalize_ethiopian_phone(phone)
        return next(
            (u for u in users if u.phone == norm and (role is None or u.role == role)),
            None,
        )

    async def _get_by_email_or_phone(identifier: str, expected_role: str) -> UserCredentialsDomain | None:
        clean = identifier.strip()
        if not clean:
            return None
        if "@" in clean:
            return _find_by_email(clean, role=expected_role)
        return _find_by_phone(clean, role=expected_role)

    auth_repo = MagicMock()
    auth_repo.get_by_email = AsyncMock(side_effect=_find_by_email)
    auth_repo.get_by_phone = AsyncMock(side_effect=_find_by_phone)
    auth_repo.get_by_email_or_phone = AsyncMock(side_effect=_get_by_email_or_phone)
    auth_repo.create_user = AsyncMock(side_effect=lambda u: users.append(u) or u)
    auth_repo.record_sign_in = AsyncMock()
    auth_repo.store_refresh_token = AsyncMock()

    customer_repo = MagicMock()
    customer_repo.create_customer = AsyncMock(
        side_effect=lambda c: customers.__setitem__(c.user_id, c) or c
    )
    customer_repo.get_by_user_id = AsyncMock(side_effect=lambda uid: customers.get(uid))

    provider_repo = MagicMock()
    provider_repo.create_provider = AsyncMock(
        side_effect=lambda p: providers.__setitem__(p.user_id, p) or p
    )
    provider_repo.get_by_user_id = AsyncMock(side_effect=lambda uid: providers.get(uid))

    handyman_repo = MagicMock()
    handyman_repo.get_by_user_id = AsyncMock(return_value=None)

    return AuthService(
        auth_repo=auth_repo,
        customer_repo=customer_repo,
        provider_repo=provider_repo,
        handyman_repo=handyman_repo,
        sms_provider=MagicMock(),
    )


@pytest.mark.asyncio
async def test_customer_and_provider_signup_and_login_roundtrip() -> None:
    service = _build_in_memory_auth_service()

    cust_signup = await service.signup_customer(
        CustomerSignupDomain(
            email="cust@example.com",
            password="cust-password",
            first_name="Abebe",
            last_name="Kebede",
            phone="0911223344",
        )
    )
    assert cust_signup.roles == ["customer"]
    assert cust_signup.customer_id is not None
    assert cust_signup.provider_id is None
    assert cust_signup.access_token
    assert cust_signup.refresh_token

    # Customer login by email and by phone variants
    cust_by_email = await service.login("cust@example.com", "cust-password", expected_role="customer")
    cust_by_phone = await service.login("+251911223344", "cust-password", expected_role="customer")
    assert cust_by_email.customer_id == cust_signup.customer_id
    assert cust_by_phone.customer_id == cust_signup.customer_id

    # Provider signup + login by email and phone
    prov_signup = await service.signup_provider(
        ProviderSignupDomain(
            email="prov@example.com",
            password="prov-password",
            first_name="Dawit",
            last_name="Tesfaye",
            phone="0922334455",
        )
    )
    assert prov_signup.roles == ["provider"]
    assert prov_signup.provider_id is not None
    assert prov_signup.customer_id is None

    prov_by_email = await service.login("prov@example.com", "prov-password", expected_role="provider")
    prov_by_phone = await service.login("0922334455", "prov-password", expected_role="provider")
    assert prov_by_email.provider_id == prov_signup.provider_id
    assert prov_by_phone.provider_id == prov_signup.provider_id

    # Customer cannot log in on provider endpoint when no provider account exists for that identifier
    with pytest.raises(InvalidCredentialsError):
        await service.login("cust@example.com", "cust-password", expected_role="provider")


@pytest.mark.asyncio
async def test_same_email_and_phone_signup_and_login_for_both_roles() -> None:
    service = _build_in_memory_auth_service()

    cust_session = await service.signup_customer(
        CustomerSignupDomain(
            email="shared@example.com",
            password="customer-secret",
            first_name="Hana",
            last_name="Bekele",
            phone="0911223344",
        )
    )
    prov_session = await service.signup_provider(
        ProviderSignupDomain(
            email="shared@example.com",
            password="provider-secret",
            first_name="Hana",
            last_name="Bekele",
            phone="+251911223344",
        )
    )

    assert cust_session.user_id != prov_session.user_id
    assert cust_session.customer_id is not None
    assert prov_session.provider_id is not None

    # Login as customer using same email & phone
    cust_login_email = await service.login("shared@example.com", "customer-secret", expected_role="customer")
    cust_login_phone = await service.login("0911223344", "customer-secret", expected_role="customer")
    assert cust_login_email.user_id == cust_session.user_id
    assert cust_login_phone.customer_id == cust_session.customer_id

    # Login as provider using same email & phone
    prov_login_email = await service.login("shared@example.com", "provider-secret", expected_role="provider")
    prov_login_phone = await service.login("0911223344", "provider-secret", expected_role="provider")
    assert prov_login_email.user_id == prov_session.user_id
    assert prov_login_phone.provider_id == prov_session.provider_id

    # Cross-role password check must fail
    with pytest.raises(InvalidCredentialsError):
        await service.login("shared@example.com", "provider-secret", expected_role="customer")
    with pytest.raises(InvalidCredentialsError):
        await service.login("0911223344", "customer-secret", expected_role="provider")


@pytest.mark.asyncio
async def test_duplicate_same_role_signup_rejected_for_same_email_or_phone() -> None:
    service = _build_in_memory_auth_service()

    await service.signup_customer(
        CustomerSignupDomain(
            email="cust@example.com",
            password="password123",
            first_name="Abebe",
            last_name="Kebede",
            phone="0911223344",
        )
    )

    # Customer: same email, different phone
    with pytest.raises(EntityConflictError):
        await service.signup_customer(
            CustomerSignupDomain(
                email="cust@example.com",
                password="password123",
                first_name="Abebe",
                last_name="Kebede",
                phone="0933445566",
            )
        )

    # Customer: different email, same phone (normalized variant)
    with pytest.raises(EntityConflictError):
        await service.signup_customer(
            CustomerSignupDomain(
                email="other@example.com",
                password="password123",
                first_name="Abebe",
                last_name="Kebede",
                phone="+251911223344",
            )
        )

    # Customer: same email AND same phone
    with pytest.raises(EntityConflictError):
        await service.signup_customer(
            CustomerSignupDomain(
                email="cust@example.com",
                password="password123",
                first_name="Abebe",
                last_name="Kebede",
                phone="0911223344",
            )
        )

    await service.signup_provider(
        ProviderSignupDomain(
            email="prov@example.com",
            password="password123",
            first_name="Dawit",
            last_name="Tesfaye",
            phone="0922334455",
        )
    )

    # Provider: same email, different phone
    with pytest.raises(EntityConflictError):
        await service.signup_provider(
            ProviderSignupDomain(
                email="prov@example.com",
                password="password123",
                first_name="Dawit",
                last_name="Tesfaye",
                phone="0944556677",
            )
        )

    # Provider: different email, same phone
    with pytest.raises(EntityConflictError):
        await service.signup_provider(
            ProviderSignupDomain(
                email="other-prov@example.com",
                password="password123",
                first_name="Dawit",
                last_name="Tesfaye",
                phone="+251922334455",
            )
        )

    # Provider: same email AND same phone
    with pytest.raises(EntityConflictError):
        await service.signup_provider(
            ProviderSignupDomain(
                email="prov@example.com",
                password="password123",
                first_name="Dawit",
                last_name="Tesfaye",
                phone="0922334455",
            )
        )


@pytest.mark.asyncio
async def test_reset_password_by_phone_via_sms_provider_challenge() -> None:
    user = UserCredentialsDomain(
        id=uuid4(),
        role="customer",
        phone="+251911223344",
        hashed_password=hash_password("old-password"),
        is_active=True,
    )
    sms_provider = MockSMSProvider()

    auth_repo = MagicMock()
    auth_repo.get_by_phone = AsyncMock(return_value=user)
    auth_repo.update_password = AsyncMock(return_value=True)
    auth_repo.revoke_refresh_tokens = AsyncMock()

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=MagicMock(),
        provider_repo=MagicMock(),
        handyman_repo=MagicMock(),
        sms_provider=sms_provider,
    )

    verification_id = await service.send_phone_otp("0911223344")
    assert verification_id
    code = sms_provider.dispatched_otps[-1]["code"]

    # Wrong code fails
    with pytest.raises(InvalidOtpError):
        await service.reset_password_by_phone(
            phone="0911223344",
            code="000000",
            new_password="new-password-1",
            verification_id=verification_id,
            role="customer",
        )

    # Correct code succeeds and revokes refresh tokens
    assert await service.reset_password_by_phone(
        phone="0911223344",
        code=code,
        new_password="new-password-1",
        verification_id=verification_id,
        role="customer",
    )
    auth_repo.update_password.assert_called_once()
    auth_repo.revoke_refresh_tokens.assert_called_once_with(user.id)

    # Reusing the same verification_id/code must fail
    with pytest.raises(InvalidOtpError):
        await service.reset_password_by_phone(
            phone="0911223344",
            code=code,
            new_password="new-password-2",
            verification_id=verification_id,
            role="customer",
        )


@pytest.mark.asyncio
async def test_change_password_revokes_tokens_and_validates_inputs() -> None:
    active_user = UserCredentialsDomain(
        id=uuid4(),
        role="customer",
        phone="+251911223344",
        hashed_password=hash_password("current-pass"),
        is_active=True,
    )
    inactive_user = UserCredentialsDomain(
        id=uuid4(),
        role="customer",
        phone="+251922334455",
        hashed_password=hash_password("current-pass"),
        is_active=False,
    )

    auth_repo = MagicMock()
    auth_repo.update_password = AsyncMock(return_value=True)
    auth_repo.revoke_refresh_tokens = AsyncMock()

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=MagicMock(),
        provider_repo=MagicMock(),
        handyman_repo=MagicMock(),
        sms_provider=MagicMock(),
    )

    # Inactive account
    auth_repo.get_by_id = AsyncMock(return_value=inactive_user)
    with pytest.raises(AccountInactiveError):
        await service.change_password(inactive_user.id, "current-pass", "new-pass-1")

    # Wrong old password
    auth_repo.get_by_id = AsyncMock(return_value=active_user)
    with pytest.raises(InvalidCredentialsError):
        await service.change_password(active_user.id, "wrong-pass", "new-pass-1")

    # Unchanged password
    with pytest.raises(ValidationError) as exc_same:
        await service.change_password(active_user.id, "current-pass", "current-pass")
    assert exc_same.value.details["reason"] == "password_unchanged"

    # Happy path
    assert await service.change_password(active_user.id, "current-pass", "new-pass-1")
    auth_repo.update_password.assert_called_once()
    auth_repo.revoke_refresh_tokens.assert_called_once_with(active_user.id)


@pytest.mark.asyncio
async def test_refresh_session_rotates_token_and_rejects_reuse_or_expiry() -> None:
    user = UserCredentialsDomain(
        id=uuid4(),
        role="customer",
        email="refresh@example.com",
        phone="+251911223344",
        hashed_password=hash_password("pass123"),
        is_active=True,
    )
    tokens: dict[str, SimpleNamespace] = {}

    async def _store(user_id: UUID, token_hash: str, expires_at: datetime) -> None:
        tokens[token_hash] = SimpleNamespace(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            revoked_at=None,
        )

    async def _revoke_by_id(token_id: UUID) -> None:
        for row in tokens.values():
            if row.id == token_id:
                row.revoked_at = datetime.now(timezone.utc)

    async def _revoke_all(user_id: UUID) -> None:
        for row in tokens.values():
            if row.user_id == user_id and row.revoked_at is None:
                row.revoked_at = datetime.now(timezone.utc)

    auth_repo = MagicMock()
    auth_repo.get_by_email = AsyncMock(return_value=None)
    auth_repo.get_by_phone = AsyncMock(return_value=None)
    auth_repo.create_user = AsyncMock(return_value=user)
    auth_repo.get_by_id = AsyncMock(return_value=user)
    auth_repo.store_refresh_token = AsyncMock(side_effect=_store)
    auth_repo.get_refresh_token_by_hash = AsyncMock(
        side_effect=lambda th: tokens.get(th)
    )
    auth_repo.revoke_refresh_token_by_id = AsyncMock(side_effect=_revoke_by_id)
    auth_repo.revoke_refresh_tokens = AsyncMock(side_effect=_revoke_all)

    customer_repo = MagicMock()
    customer_repo.create_customer = AsyncMock()
    customer_repo.get_by_user_id = AsyncMock(return_value=SimpleNamespace(id=uuid4()))
    provider_repo = MagicMock()
    provider_repo.get_by_user_id = AsyncMock(return_value=None)
    handyman_repo = MagicMock()
    handyman_repo.get_by_user_id = AsyncMock(return_value=None)

    service = AuthService(
        auth_repo=auth_repo,
        customer_repo=customer_repo,
        provider_repo=provider_repo,
        handyman_repo=handyman_repo,
        sms_provider=MagicMock(),
    )

    # Initial signup issues first refresh token
    initial = await service.signup_customer(
        CustomerSignupDomain(
            email="refresh@example.com",
            password="pass123",
            first_name="Abebe",
            last_name="Kebede",
            phone="0911223344",
        )
    )
    auth_repo.get_by_id = AsyncMock(
        return_value=UserCredentialsDomain(
            id=initial.user_id,
            role="customer",
            email="refresh@example.com",
            phone="+251911223344",
            is_active=True,
        )
    )

    # Refresh rotates token
    refreshed = await service.refresh_session(initial.refresh_token)
    assert refreshed.access_token
    assert refreshed.refresh_token != initial.refresh_token
    assert refreshed.roles == ["customer"]

    # Reusing the rotated (revoked) refresh token fails AND revokes the new token too
    with pytest.raises(InvalidRefreshTokenError):
        await service.refresh_session(initial.refresh_token)
    with pytest.raises(InvalidRefreshTokenError):
        await service.refresh_session(refreshed.refresh_token)

    # Expired refresh token fails
    expired_raw = "expired-raw-token"
    await _store(
        initial.user_id,
        hash_refresh_token(expired_raw),
        datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    with pytest.raises(InvalidRefreshTokenError):
        await service.refresh_session(expired_raw)
