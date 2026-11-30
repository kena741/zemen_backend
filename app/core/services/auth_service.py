"""Core business logic service for Authentication, Pluggable SMS OTP, and Sessions."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from app.config import settings
from app.core.auth.hashing import hash_password, verify_password
from app.core.auth.jwt import create_access_token, generate_refresh_token, hash_refresh_token
from app.core.sms.provider import SMSProvider, get_sms_provider
from app.core.utils.phone import normalize_ethiopian_phone
from app.domain.auth import (
    AuthSessionDomain,
    CustomerSignupDomain,
    ProviderSignupDomain,
    UserCredentialsDomain,
)
from app.domain.customer import CustomerDomain
from app.domain.exceptions import (
    AccountInactiveError,
    EntityConflictError,
    EntityNotFoundError,
    InvalidCredentialsError,
    InvalidOtpError,
    InvalidRefreshTokenError,
    RoleMismatchError,
    ValidationError,
)
from app.domain.provider import ProviderDomain
from app.persistence.repositories.auth_repo import AuthRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.handyman_repo import HandymanRepository
from app.persistence.repositories.provider_repo import ProviderRepository

logger = logging.getLogger(__name__)


class AuthService:
    """Service orchestrating user registration, login, OTP dispatch, and tokens."""

    def __init__(
        self,
        auth_repo: AuthRepository,
        customer_repo: CustomerRepository,
        provider_repo: ProviderRepository,
        handyman_repo: HandymanRepository,
        sms_provider: SMSProvider | None = None,
    ) -> None:
        self.auth_repo = auth_repo
        self.customer_repo = customer_repo
        self.provider_repo = provider_repo
        self.handyman_repo = handyman_repo
        self.sms_provider = sms_provider or get_sms_provider()

    async def _create_user_for_signup(
        self,
        email: str | None,
        norm_phone: str,
        password: str,
        target_role: str,
    ) -> UUID:
        """Create a role-scoped User for signup.

        Under role-scoped uniqueness, the same email or phone may exist
        for both 'customer' and 'provider' with independent passwords.
        """
        existing: UserCredentialsDomain | None = None
        if email:
            existing = await self.auth_repo.get_by_email(email, role=target_role)
        if not existing:
            existing = await self.auth_repo.get_by_phone(norm_phone, role=target_role)

        if existing:
            raise EntityConflictError(
                f"A {target_role} account with this email or phone is already registered."
            )

        user_id = uuid4()
        user_cred = UserCredentialsDomain(
            id=user_id,
            role=target_role,
            email=email.lower().strip() if email else None,
            phone=norm_phone,
            hashed_password=hash_password(password),
            is_active=True,
            phone_confirmed_at=datetime.now(timezone.utc),
        )
        await self.auth_repo.create_user(user_cred)
        return user_id

    async def signup_customer(self, command: CustomerSignupDomain) -> AuthSessionDomain:
        """Register a new customer, persist profile, and issue auth tokens."""
        norm_phone = normalize_ethiopian_phone(command.phone)
        user_id = await self._create_user_for_signup(
            email=command.email,
            norm_phone=norm_phone,
            password=command.password,
            target_role="customer",
        )

        # Create linked customer profile
        customer_id = uuid4()
        customer = CustomerDomain(
            id=customer_id,
            user_id=user_id,
            first_name=command.first_name,
            last_name=command.last_name,
            phone=norm_phone,
            email=command.email,
            country_code=command.country_code or "+251",
            user_name=command.user_name or f"{command.first_name}_{command.last_name}".lower(),
            profile_pic=command.profile_pic,
            fcm_token=command.fcm_token,
            login_type=command.login_type,
            wallet_amount=command.wallet_amount,
            address=command.address,
            signup_source="mobile_signup",
        )
        await self.customer_repo.create_customer(customer)

        return await self._create_session(
            user_id=user_id,
            email=command.email,
            roles=["customer"],
            customer_id=customer_id,
            user_data={
                "id": str(user_id),
                "email": command.email,
                "phone": norm_phone,
                "first_name": command.first_name,
                "last_name": command.last_name,
                "customer_id": str(customer_id),
            },
        )

    async def signup_provider(self, command: ProviderSignupDomain) -> AuthSessionDomain:
        """Register a new provider, persist profile, and issue auth tokens."""
        norm_phone = normalize_ethiopian_phone(command.phone)
        user_id = await self._create_user_for_signup(
            email=command.email,
            norm_phone=norm_phone,
            password=command.password,
            target_role="provider",
        )

        # Create linked provider profile
        provider_id = uuid4()
        provider = ProviderDomain(
            id=provider_id,
            user_id=user_id,
            email=command.email,
            first_name=command.first_name,
            last_name=command.last_name,
            user_name=command.user_name or f"{command.first_name}_{command.last_name}".lower(),
            phone_number=norm_phone,
            profile_image=command.profile_image,
            country_code=command.country_code or "+251",
            address=command.address,
            category_id=command.category_id,
            profession_id=command.profession_id,
            fcm_token=command.fcm_token,
            active=True,
            activation_paid=False,
            service_tier_max=0,
            signup_source="mobile_signup",
        )
        await self.provider_repo.create_provider(provider)

        return await self._create_session(
            user_id=user_id,
            email=command.email,
            roles=["provider"],
            provider_id=provider_id,
            user_data={
                "id": str(user_id),
                "email": command.email,
                "phone": norm_phone,
                "first_name": command.first_name,
                "last_name": command.last_name,
                "provider_id": str(provider_id),
            },
        )

    async def _resolve_roles_and_profiles(
        self, user_id: UUID
    ) -> tuple[list[str], Any | None, Any | None, Any | None]:
        """Load linked customer, provider, and handyman profiles and derive roles."""
        customer = await self.customer_repo.get_by_user_id(user_id)
        provider = await self.provider_repo.get_by_user_id(user_id)
        handyman = await self.handyman_repo.get_by_user_id(user_id)

        roles: list[str] = []
        if customer:
            roles.append("customer")
        if provider:
            roles.append("provider")
        if handyman:
            roles.append("handyman")
        if not roles:
            roles = ["authenticated"]

        return roles, customer, provider, handyman

    @staticmethod
    def _build_login_user_data(
        user: UserCredentialsDomain,
        roles: list[str],
        customer: Any | None,
        provider: Any | None,
    ) -> dict[str, Any]:
        """Assemble the user summary payload returned on login."""
        user_data: dict[str, Any] = {
            "id": str(user.id),
            "email": user.email,
            "phone": user.phone,
            "roles": roles,
        }
        if customer:
            user_data["customer"] = {
                "id": str(customer.id),
                "name": customer.full_name,
                "phone": customer.phone,
            }
        if provider:
            user_data["provider"] = {
                "id": str(provider.id),
                "name": provider.full_name,
                "phone": provider.phone_number,
            }
        return user_data

    async def login(
        self,
        identifier: str,
        password: str,
        expected_role: str,
    ) -> AuthSessionDomain:
        """Authenticate user by email or role-scoped phone and return linked session."""
        if not identifier.strip():
            raise InvalidCredentialsError("Email or phone number is required.")

        user = await self.auth_repo.get_by_email_or_phone(
            identifier, expected_role=expected_role
        )
        if not user or not user.hashed_password or not verify_password(password, user.hashed_password):
            raise InvalidCredentialsError()
        if not user.is_active:
            raise AccountInactiveError()

        await self.auth_repo.record_sign_in(user.id)

        roles, customer, provider, handyman = await self._resolve_roles_and_profiles(user.id)
        if expected_role not in roles:
            raise RoleMismatchError(required_role=expected_role, actual_roles=roles)

        user_data = self._build_login_user_data(user, roles, customer, provider)
        return await self._create_session(
            user_id=user.id,
            email=user.email,
            roles=roles,
            customer_id=customer.id if customer else None,
            provider_id=provider.id if provider else None,
            handyman_id=handyman.id if handyman else None,
            user_data=user_data,
        )

    async def send_phone_otp(
        self,
        phone: str,
        message_prefix: str = "Your verification code is",
        ttl_seconds: int = 300,
        code_length: int = 6,
    ) -> str:
        """Dispatch an OTP challenge via the configured SMS provider and return verification_id."""
        norm_phone = normalize_ethiopian_phone(phone)
        res = await self.sms_provider.send_challenge(
            recipient=norm_phone,
            code_length=code_length,
            ttl_seconds=ttl_seconds,
            message_prefix=message_prefix,
        )
        if not res or res.get("acknowledge") != "success":
            logger.warning("SMS provider failed to deliver OTP challenge to %s", norm_phone)
            raise ValidationError("Failed to dispatch SMS verification code. Please try again.")

        payload = res.get("response") or {}
        return str(payload.get("verificationId") or payload.get("verification_id") or "")

    async def verify_phone_otp(
        self,
        phone: str,
        code: str,
        verification_id: str | None = None,
    ) -> bool:
        """Verify the supplied OTP code against the SMS provider."""
        norm_phone = normalize_ethiopian_phone(phone)
        is_valid = await self.sms_provider.verify_challenge(
            code=code,
            recipient=norm_phone,
            verification_id=verification_id,
        )
        if not is_valid:
            raise InvalidOtpError()
        return True

    async def send_plain_sms(self, recipient: str, message: str) -> bool:
        """Send a plain text SMS message via the pluggable provider."""
        norm_phone = normalize_ethiopian_phone(recipient)
        return await self.sms_provider.send_sms(norm_phone, message)

    async def check_phone_registered(self, phone: str, role: str) -> None:
        """Ensure a user exists for the given phone number and role."""
        user = await self.auth_repo.get_by_phone(phone, role=role)
        if not user:
            raise EntityNotFoundError("User", phone)

    async def reset_password_by_phone(
        self,
        phone: str,
        code: str,
        new_password: str,
        role: str,
        verification_id: str | None = None,
    ) -> bool:
        """Verify OTP challenge and update the role-scoped user's password."""
        norm_phone = normalize_ethiopian_phone(phone)
        is_valid = await self.sms_provider.verify_challenge(
            code=code,
            recipient=norm_phone,
            verification_id=verification_id,
        )
        if not is_valid:
            raise InvalidOtpError("Invalid or expired OTP code.")

        user = await self.auth_repo.get_by_phone(norm_phone, role=role)
        if not user:
            raise EntityNotFoundError("User", norm_phone)
        if not user.is_active:
            raise AccountInactiveError()

        new_hash = hash_password(new_password)
        await self.auth_repo.update_password(user.id, new_hash)
        await self.auth_repo.revoke_refresh_tokens(user.id)
        return True

    async def change_password(
        self,
        user_id: UUID,
        old_password: str,
        new_password: str,
    ) -> bool:
        """Update password for an authenticated user and revoke existing refresh tokens."""
        user = await self.auth_repo.get_by_id(user_id)
        if not user or not user.hashed_password:
            raise EntityNotFoundError("User", str(user_id))
        if not user.is_active:
            raise AccountInactiveError()

        if not verify_password(old_password, user.hashed_password):
            raise InvalidCredentialsError("Incorrect current password.")
        if verify_password(new_password, user.hashed_password):
            raise ValidationError(
                "New password must be different from the current password.",
                details={"reason": "password_unchanged"},
            )

        new_hash = hash_password(new_password)
        await self.auth_repo.update_password(user_id, new_hash)
        await self.auth_repo.revoke_refresh_tokens(user_id)
        return True

    async def _build_session_for_user(self, user: UserCredentialsDomain) -> AuthSessionDomain:
        """Load linked profiles for an active user and issue a new session."""
        roles, customer, provider, handyman = await self._resolve_roles_and_profiles(user.id)
        user_data = {
            "id": str(user.id),
            "email": user.email,
            "phone": user.phone,
            "roles": roles,
        }
        return await self._create_session(
            user_id=user.id,
            email=user.email,
            roles=roles,
            customer_id=customer.id if customer else None,
            provider_id=provider.id if provider else None,
            handyman_id=handyman.id if handyman else None,
            user_data=user_data,
        )

    async def restore_session(self, user_id: UUID) -> AuthSessionDomain:
        """Restore active session and profile links for an authenticated user ID."""
        user = await self.auth_repo.get_by_id(user_id)
        if not user:
            raise EntityNotFoundError("User", str(user_id))
        if not user.is_active:
            raise AccountInactiveError()

        return await self._build_session_for_user(user)

    async def refresh_session(self, refresh_token: str) -> AuthSessionDomain:
        """Validate and rotate a refresh token, issuing a new access + refresh token pair."""
        clean_token = refresh_token.strip()
        if not clean_token:
            raise InvalidRefreshTokenError()

        token_hash = hash_refresh_token(clean_token)
        token_row = await self.auth_repo.get_refresh_token_by_hash(token_hash)
        if not token_row:
            raise InvalidRefreshTokenError()

        if token_row.revoked_at is not None:
            # Reuse of a rotated/revoked token may indicate theft; revoke all active tokens.
            await self.auth_repo.revoke_refresh_tokens(token_row.user_id)
            raise InvalidRefreshTokenError("Refresh token has been revoked.")

        expires_at = token_row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise InvalidRefreshTokenError("Refresh token has expired.")

        user = await self.auth_repo.get_by_id(token_row.user_id)
        if not user:
            raise InvalidRefreshTokenError()
        if not user.is_active:
            raise AccountInactiveError()

        await self.auth_repo.revoke_refresh_token_by_id(token_row.id)
        return await self._build_session_for_user(user)

    async def logout(self, user_id: UUID) -> None:
        """Invalidate session by revoking active refresh tokens."""
        await self.auth_repo.revoke_refresh_tokens(user_id)

    async def delete_customer_account(self, user_id: UUID, customer_id: UUID) -> bool:
        """Soft-delete customer account and revoke tokens."""
        await self.auth_repo.soft_delete_user(user_id)
        await self.customer_repo.archive(customer_id, True)
        await self.auth_repo.revoke_refresh_tokens(user_id)
        return True

    async def _create_token(
        self,
        user_id: UUID,
        email: str | None,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
        handyman_id: UUID | None = None,
    ) -> tuple[str, str]:
        """Create access and refresh tokens and persist the hashed refresh token."""
        primary_role = roles[0] if roles else "authenticated"
        access_token = create_access_token(
            user_id=user_id,
            email=email,
            role=primary_role,
            extra_claims={
                "roles": roles,
                "customer_id": str(customer_id) if customer_id else None,
                "provider_id": str(provider_id) if provider_id else None,
                "handyman_id": str(handyman_id) if handyman_id else None,
            },
        )

        raw_refresh, token_hash = generate_refresh_token()
        expires_at = datetime.now(timezone.utc) + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
        await self.auth_repo.store_refresh_token(user_id, token_hash, expires_at)
        return access_token, raw_refresh

    async def _create_session(
        self,
        user_id: UUID,
        email: str | None,
        roles: list[str],
        customer_id: UUID | None = None,
        provider_id: UUID | None = None,
        handyman_id: UUID | None = None,
        user_data: dict[str, Any] | None = None,
    ) -> AuthSessionDomain:
        """Issue tokens and assemble the AuthSessionDomain response payload."""
        access_token, raw_refresh = await self._create_token(
            user_id=user_id,
            email=email,
            roles=roles,
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
        )

        return AuthSessionDomain(
            user_id=user_id,
            access_token=access_token,
            refresh_token=raw_refresh,
            token_type="bearer",
            expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            roles=roles,
            customer_id=customer_id,
            provider_id=provider_id,
            handyman_id=handyman_id,
            user=user_data or {},
        )

