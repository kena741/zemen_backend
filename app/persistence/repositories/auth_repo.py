"""Repository for user authentication credentials and token sessions."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Select, func, select, update

from app.core.utils.phone import get_phone_search_variants, normalize_ethiopian_phone
from app.domain.auth import UserCredentialsDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.admin import Admin
from app.persistence.sqlalchemy.models.identity import Customer, Handyman, Provider
from app.persistence.sqlalchemy.models.users import User, UserRefreshToken


class AuthRepository(BaseRepository[User, UserCredentialsDomain]):
    """Async repository managing user persistence and token sessions."""

    model = User

    def to_domain(self, entity: User) -> UserCredentialsDomain:
        return UserCredentialsDomain(
            id=entity.id,
            role=entity.role,
            email=entity.email,
            phone=entity.phone,
            hashed_password=entity.hashed_password,
            is_active=entity.is_active,
            email_confirmed_at=entity.email_confirmed_at,
            phone_confirmed_at=entity.phone_confirmed_at,
        )

    def to_model(self, domain: UserCredentialsDomain) -> User:
        return User(
            id=domain.id,
            role=domain.role,
            email=domain.email.lower() if domain.email else None,
            phone=normalize_ethiopian_phone(domain.phone) if domain.phone else None,
            hashed_password=domain.hashed_password,
            is_active=domain.is_active,
            email_confirmed_at=domain.email_confirmed_at,
            phone_confirmed_at=domain.phone_confirmed_at,
        )

    def _email_query(self, email: str, role: str | None = None) -> Select[tuple[User]]:
        clean_email = email.strip().lower()
        stmt = (
            select(User)
            .where(func.lower(User.email) == clean_email)
            .where(User.deleted_at.is_(None))
        )
        if role is not None:
            stmt = stmt.where(User.role == role)
        return stmt.order_by(User.created_at.asc())

    def _phone_query(self, phone: str, role: str | None = None) -> Select[tuple[User]]:
        variants = get_phone_search_variants(phone)
        stmt = (
            select(User)
            .where(User.phone.in_(variants))
            .where(User.deleted_at.is_(None))
        )
        if role is not None:
            stmt = stmt.where(User.role == role)
        return stmt.order_by(User.created_at.asc())

    async def get_by_email(
        self, email: str, role: str | None = None
    ) -> UserCredentialsDomain | None:
        """Find active user by email (case-insensitive), optionally scoped by role."""
        res = await self.session.execute(self._email_query(email, role=role))
        user = res.scalars().first()
        return self.to_domain(user) if user else None

    async def list_by_email(
        self, email: str, role: str | None = None
    ) -> list[UserCredentialsDomain]:
        """Find all active users matching email (case-insensitive), optionally scoped by role."""
        res = await self.session.execute(self._email_query(email, role=role))
        return [self.to_domain(u) for u in res.scalars().all()]

    async def get_by_phone(
        self, phone: str, role: str | None = None
    ) -> UserCredentialsDomain | None:
        """Find first active user by phone considering Ethiopian variants, optionally scoped by role."""
        res = await self.session.execute(self._phone_query(phone, role=role))
        user = res.scalars().first()
        return self.to_domain(user) if user else None

    async def list_by_phone(
        self, phone: str, role: str | None = None
    ) -> list[UserCredentialsDomain]:
        """Find all active users matching phone considering Ethiopian variants, optionally scoped by role."""
        res = await self.session.execute(self._phone_query(phone, role=role))
        return [self.to_domain(u) for u in res.scalars().all()]

    async def _get_user_by_profile_phone(
        self, profile_model: type[Customer] | type[Provider], phone_col: Any, phone: str
    ) -> UserCredentialsDomain | None:
        """Resolve first active user linked to an unarchived Customer/Provider profile by phone."""
        variants = get_phone_search_variants(phone)
        stmt = (
            select(User)
            .join(profile_model, profile_model.user_id == User.id)
            .where(phone_col.in_(variants))
            .where(profile_model.archived_at.is_(None))
            .where(User.deleted_at.is_(None))
            .order_by(User.created_at.asc())
        )
        res = await self.session.execute(stmt)
        user = res.scalars().first()
        return self.to_domain(user) if user else None

    async def get_user_by_customer_phone(self, phone: str) -> UserCredentialsDomain | None:
        """Resolve active user linked to a Customer profile with matching phone."""
        return await self._get_user_by_profile_phone(Customer, Customer.phone, phone)

    async def get_user_by_provider_phone(self, phone: str) -> UserCredentialsDomain | None:
        """Resolve active user linked to a Provider profile with matching phoneNumber."""
        return await self._get_user_by_profile_phone(Provider, Provider.phone_number, phone)

    async def get_by_email_or_phone(
        self,
        identifier: str,
        expected_role: str,
    ) -> UserCredentialsDomain | None:
        """Resolve unique user for email or phone login, scoped by expected_role."""
        clean_identifier = identifier.strip()
        if not clean_identifier:
            return None

        if "@" in clean_identifier:
            return await self.get_by_email(clean_identifier, role=expected_role)

        user = await self.get_by_phone(clean_identifier, role=expected_role)
        if user:
            return user

        fallback_lookup = {
            "customer": self.get_user_by_customer_phone,
            "provider": self.get_user_by_provider_phone,
        }.get(expected_role)
        return await fallback_lookup(clean_identifier) if fallback_lookup else None

    async def create_user(
        self,
        domain: UserCredentialsDomain,
    ) -> UserCredentialsDomain:
        """Create a new user record."""
        user = self.to_model(domain)
        self.session.add(user)
        await self.session.flush()
        return self.to_domain(user)

    async def update_password(self, user_id: UUID, hashed_password: str) -> bool:
        """Update password hash for a user."""
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(hashed_password=hashed_password, updated_at=func.now())
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        return res.rowcount > 0

    async def mark_phone_confirmed(self, user_id: UUID) -> None:
        """Mark user's phone number as confirmed."""
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(phone_confirmed_at=func.now(), updated_at=func.now())
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def record_sign_in(self, user_id: UUID) -> None:
        """Record last sign-in timestamp."""
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(last_sign_in_at=func.now())
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def store_refresh_token(
        self,
        user_id: UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> None:
        """Store hashed refresh token for session tracking."""
        token_row = UserRefreshToken(
            id=uuid4(),
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        self.session.add(token_row)
        await self.session.flush()

    async def get_refresh_token_by_hash(self, token_hash: str) -> UserRefreshToken | None:
        """Look up a refresh token record by its SHA-256 hash."""
        stmt = select(UserRefreshToken).where(UserRefreshToken.token_hash == token_hash)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def revoke_refresh_token_by_id(self, token_id: UUID) -> None:
        """Revoke a single refresh token row (used during token rotation)."""
        stmt = (
            update(UserRefreshToken)
            .where(UserRefreshToken.id == token_id)
            .where(UserRefreshToken.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def revoke_refresh_tokens(self, user_id: UUID) -> None:
        """Revoke all active refresh tokens for user upon sign out."""
        stmt = (
            update(UserRefreshToken)
            .where(UserRefreshToken.user_id == user_id)
            .where(UserRefreshToken.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def soft_delete_user(self, user_id: UUID) -> bool:
        """Soft-delete user by setting deleted_at and deactivating."""
        stmt = (
            update(User)
            .where(User.id == user_id)
            .where(User.deleted_at.is_(None))
            .values(
                is_active=False,
                deleted_at=func.now(),
                updated_at=func.now(),
            )
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        return res.rowcount > 0

    async def has_linked_profiles(self, user_id: UUID) -> bool:
        """Return True if any Customer, Provider, Handyman, or Admin profile references user_id."""
        for profile_model in (Customer, Provider, Handyman, Admin):
            stmt = select(profile_model.id).where(profile_model.user_id == user_id).limit(1)
            res = await self.session.execute(stmt)
            if res.scalar_one_or_none() is not None:
                return True
        return False

    async def soft_delete_user_if_unlinked(self, user_id: UUID) -> bool:
        """Soft-delete user and revoke refresh tokens when no profiles still reference user_id."""
        if await self.has_linked_profiles(user_id):
            return False
        deleted = await self.soft_delete_user(user_id)
        await self.revoke_refresh_tokens(user_id)
        return deleted

