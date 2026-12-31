"""Admin Authentication and Session Service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, update

from app.config import settings
from app.core.auth.hashing import verify_password
from app.core.auth.jwt import create_access_token, generate_refresh_token, hash_refresh_token
from app.domain.auth import AdminUserDomain
from app.persistence.repositories.admin_role_repo import AdminRoleRepository
from app.persistence.repositories.admin_user_repo import AdminUserRepository
from app.persistence.sqlalchemy.models.users import User, UserRefreshToken


@dataclass(frozen=True)
class AdminLoginResult:
    admin: AdminUserDomain
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AdminAuthService:
    """Manages admin credentials validation and session token generation."""

    def __init__(
        self,
        admin_user_repo: AdminUserRepository,
        admin_role_repo: AdminRoleRepository,
    ) -> None:
        self.admin_user_repo = admin_user_repo
        self.admin_role_repo = admin_role_repo

    async def authenticate_admin(self, email: str, password: str) -> AdminLoginResult:
        """Validate credentials against User + Admin tables and issue JWT pair."""
        lookup = await self.admin_user_repo.get_by_email(email)
        if not lookup:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        admin_domain, user_entity = lookup

        if not user_entity.is_active or not admin_domain.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin account is disabled",
            )

        if not user_entity.hashed_password or not verify_password(password, user_entity.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        return await self._issue_admin_tokens(admin_domain, user_entity)

    async def refresh_admin(self, refresh_token: str) -> AdminLoginResult:
        """Validate and rotate an admin refresh token, issuing a new JWT pair."""
        clean_token = refresh_token.strip()
        if not clean_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token",
            )

        token_hash = hash_refresh_token(clean_token)
        stmt = select(UserRefreshToken).where(UserRefreshToken.token_hash == token_hash)
        token_row = (await self.admin_user_repo.session.execute(stmt)).scalar_one_or_none()
        if not token_row:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token",
            )

        if token_row.revoked_at is not None:
            await self.admin_user_repo.session.execute(
                update(UserRefreshToken)
                .where(UserRefreshToken.user_id == token_row.user_id)
                .where(UserRefreshToken.revoked_at.is_(None))
                .values(revoked_at=func.now())
            )
            await self.admin_user_repo.session.flush()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has been revoked",
            )

        expires_at = token_row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has expired",
            )

        lookup = await self.admin_user_repo.get_with_user_by_user_id(token_row.user_id)
        if not lookup:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token",
            )

        admin_domain, user_entity = lookup
        if not user_entity.is_active or not admin_domain.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin account is disabled",
            )

        await self.admin_user_repo.session.execute(
            update(UserRefreshToken)
            .where(UserRefreshToken.id == token_row.id)
            .where(UserRefreshToken.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
        await self.admin_user_repo.session.flush()

        return await self._issue_admin_tokens(admin_domain, user_entity)

    async def _issue_admin_tokens(
        self,
        admin_domain: AdminUserDomain,
        user_entity: User,
    ) -> AdminLoginResult:
        """Issue access and refresh tokens for an active admin user."""
        access_token = create_access_token(
            user_id=user_entity.id,
            email=user_entity.email,
            role="authenticated",
            extra_claims={"admin_role": admin_domain.role},
        )

        raw_refresh, token_hash = generate_refresh_token()
        refresh_expires = datetime.now(timezone.utc) + timedelta(
            days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS
        )
        refresh_record = UserRefreshToken(
            user_id=user_entity.id,
            token_hash=token_hash,
            expires_at=refresh_expires,
        )
        self.admin_user_repo.session.add(refresh_record)
        await self.admin_user_repo.session.flush()

        return AdminLoginResult(
            admin=admin_domain,
            access_token=access_token,
            refresh_token=raw_refresh,
        )
