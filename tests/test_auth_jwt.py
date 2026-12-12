"""Tests for custom JWT token issuance, verification, and password hashing."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest

from app.config import settings
from app.core.auth.hashing import hash_password, verify_password
from app.core.auth.jwt import (
    create_access_token,
    decode_token,
    generate_refresh_token,
    hash_refresh_token,
)


def test_password_hashing():
    raw_password = "super-secret-password-123"
    hashed = hash_password(raw_password)
    assert hashed != raw_password
    assert verify_password(raw_password, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_jwt_issuance_and_decoding():
    user_id = uuid4()
    email = "testuser@example.com"
    token = create_access_token(user_id=user_id, email=email, role="customer")

    claims = decode_token(token)
    assert claims["sub"] == str(user_id)
    assert claims["email"] == email
    assert claims["role"] == "customer"
    assert "exp" in claims
    assert "jti" in claims


def test_refresh_token_generation_and_hashing():
    raw_token, token_hash = generate_refresh_token()
    assert len(raw_token) > 40
    assert hash_refresh_token(raw_token) == token_hash


def test_decode_token_tolerates_minor_clock_skew_and_rejects_expired():
    user_id = uuid4()
    now = datetime.now(timezone.utc)

    # Token with iat 3s ahead (minor NTP/VM clock skew) should decode cleanly
    skewed_token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": int((now + timedelta(seconds=3)).timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    claims = decode_token(skewed_token)
    assert claims["sub"] == str(user_id)

    # Token expired well past leeway should still be rejected
    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": int((now - timedelta(minutes=10)).timestamp()),
            "exp": int((now - timedelta(minutes=1)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(expired_token)

