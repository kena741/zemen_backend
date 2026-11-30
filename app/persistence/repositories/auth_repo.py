"""Repository for user authentication credentials and token sessions."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Select, func, select, update

from app.core.utils.phone import get_phone_search_variants, normalize_ethiopian_phone
from app.domain.auth import UserCredentialsDomain
from app.persistence.repositories.base import BaseRepository
from app.persistence.sqlalchemy.models.identity import Customer, Provider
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

    async def list_users_by_customer_phone(self, phone: str) -> list[UserCredentialsDomain]:
        """Resolve active users linked to a Customer profile with matching phone."""
        variants = get_phone_search_variants(phone)
        stmt = (
            select(User)
            .join(Customer, Customer.user_id == User.id)
            .where(Customer.phone.in_(variants))
            .where(Customer.archived_at.is_(None))
            .where(User.deleted_at.is_(None))
            .order_by(User.created_at.asc())
        )
        res = await self.session.execute(stmt)
        return [self.to_domain(u) for u in res.scalars().all()]

    async def list_users_by_provider_phone(self, phone: str) -> list[UserCredentialsDomain]:
        """Resolve active users linked to a Provider profile with matching phoneNumber."""
        variants = get_phone_search_variants(phone)
        stmt = (
            select(User)
            .join(Provider, Provider.user_id == User.id)
            .where(Provider.phone_number.in_(variants))
            .where(Provider.archived_at.is_(None))
            .where(User.deleted_at.is_(None))
            .order_by(User.created_at.asc())
        )
        res = await self.session.execute(stmt)
        return [self.to_domain(u) for u in res.scalars().all()]

    async def list_by_email_or_phone(
        self,
        identifier: str,
        expected_role: str | None = None,
    ) -> list[UserCredentialsDomain]:
        """Resolve candidate users for email or phone login, scoped by expected_role when provided."""
        if "@" in identifier:
            return await self.list_by_email(identifier, role=expected_role)

        if expected_role is not None:
            users = await self.list_by_phone(identifier, role=expected_role)
            if users:
                return users
            if expected_role == "customer":
                return await self.list_users_by_customer_phone(identifier)
            if expected_role == "provider":
                return await self.list_users_by_provider_phone(identifier)
            return []

        return await self.list_by_phone(identifier)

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
            .values(
                is_active=False,
                deleted_at=func.now(),
                updated_at=func.now(),
            )
        )
        res = await self.session.execute(stmt)
        await self.session.flush()
        return res.rowcount > 0

