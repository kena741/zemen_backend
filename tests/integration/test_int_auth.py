"""
Integration tests: Auth endpoints.

Coverage
--------
POST   /api/v1/auth/signup/customer           — register customer
POST   /api/v1/auth/signup/provider           — register provider
POST   /api/v1/auth/login/customer            — customer login
POST   /api/v1/auth/login/provider            — provider login
POST   /api/v1/auth/password/reset/check-phone — check registered phone
POST   /api/v1/auth/password/reset/phone      — reset password with OTP
POST   /api/v1/auth/password/change           — change password
GET    /api/v1/auth/me                        — introspect token
POST   /api/v1/auth/logout                    — revoke session
POST   /api/v1/auth/session/restore           — issue fresh tokens
DELETE /api/v1/auth/account                   — soft-delete customer account
POST   /api/v1/auth/otp/send                  — send OTP
"""

from __future__ import annotations

import pytest

from app.core.sms.provider import MockSMSProvider, set_sms_provider


# ============================================================
#  Customer signup
# ============================================================

@pytest.mark.asyncio
async def test_signup_customer_201(client):
    """Happy path: new customer → 201 with tokens and customer_id."""
    payload = {
        "phone": "+251922000001",
        "password": "SecurePass1!",
        "firstName": "Abebe",
        "lastName": "Kebede",
        "countryCode": "+251",
    }
    resp = await client.post("/api/v1/auth/signup/customer", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert "accessToken" in body or "access_token" in body
    assert body.get("customerId") is not None or body.get("customer_id") is not None


@pytest.mark.asyncio
async def test_signup_customer_duplicate_phone_409(client):
    """Signing up with an already-registered phone returns 409."""
    payload = {
        "phone": "+251922000002",
        "password": "SecurePass1!",
        "firstName": "Test",
        "lastName": "User",
    }
    resp1 = await client.post("/api/v1/auth/signup/customer", json=payload)
    assert resp1.status_code == 201, resp1.text

    resp2 = await client.post("/api/v1/auth/signup/customer", json=payload)
    assert resp2.status_code == 409


@pytest.mark.asyncio
async def test_signup_customer_missing_phone_422(client):
    """Missing required `phone` field → 422 Unprocessable Entity."""
    payload = {
        "password": "SecurePass1!",
        "firstName": "Test",
        "lastName": "User",
    }
    resp = await client.post("/api/v1/auth/signup/customer", json=payload)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_signup_customer_missing_password_422(client):
    payload = {
        "phone": "+251922000003",
        "firstName": "Test",
        "lastName": "User",
    }
    resp = await client.post("/api/v1/auth/signup/customer", json=payload)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_signup_customer_short_password_422(client):
    """Password shorter than 6 characters → 422."""
    payload = {
        "phone": "+251922000004",
        "password": "123",
        "firstName": "Test",
        "lastName": "User",
    }
    resp = await client.post("/api/v1/auth/signup/customer", json=payload)
    assert resp.status_code == 422


# ============================================================
#  Provider signup
# ============================================================

@pytest.mark.asyncio
async def test_signup_provider_201(client):
    """Happy path: new provider → 201 with tokens and provider_id."""
    payload = {
        "phone": "+251933000001",
        "password": "SecurePass1!",
        "firstName": "Dawit",
        "lastName": "Haile",
        "countryCode": "+251",
    }
    resp = await client.post("/api/v1/auth/signup/provider", json=payload)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body.get("providerId") is not None or body.get("provider_id") is not None


# ============================================================
#  Login
# ============================================================

@pytest.mark.asyncio
async def test_login_customer_success_200(client, seed_customer):
    """Customer login with correct phone + password returns 200 and tokens."""
    phone = "+251944000001"
    password = "LoginPass1!"
    await seed_customer(phone=phone, password=password)

    resp = await client.post(
        "/api/v1/auth/login/customer",
        json={"phone": phone, "password": password},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "accessToken" in body or "access_token" in body


@pytest.mark.asyncio
async def test_login_wrong_password_401(client, seed_user):
    phone = "+251944000002"
    await seed_user(phone=phone, password="CorrectPass!")

    resp = await client.post(
        "/api/v1/auth/login/customer",
        json={"phone": phone, "password": "WrongPass!"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_phone_401(client):
    """Non-existent phone returns 401 Unauthorized to prevent user enumeration."""
    resp = await client.post(
        "/api/v1/auth/login/customer",
        json={"phone": "+251999999999", "password": "AnyPass1!"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_missing_identifier_422(client):
    """Login with neither phone nor email → 422."""
    resp = await client.post(
        "/api/v1/auth/login/customer",
        json={"password": "SomePass1!"},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_signup_and_login_same_email_and_phone_for_customer_and_provider(client):
    """Same email and phone can register both customer and provider with independent logins."""
    email = "shared.int@example.com"
    phone = "0944000099"

    cust_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "phone": phone,
            "password": "CustomerPass1!",
            "firstName": "Abebe",
            "lastName": "Kebede",
        },
    )
    assert cust_resp.status_code == 201, cust_resp.text

    prov_resp = await client.post(
        "/api/v1/auth/signup/provider",
        json={
            "email": email,
            "phone": phone,
            "password": "ProviderPass1!",
            "firstName": "Abebe",
            "lastName": "Kebede",
        },
    )
    assert prov_resp.status_code == 201, prov_resp.text

    login_cust = await client.post(
        "/api/v1/auth/login/customer",
        json={"email": email, "password": "CustomerPass1!"},
    )
    assert login_cust.status_code == 200, login_cust.text
    assert "customer" in login_cust.json()["roles"]

    login_prov = await client.post(
        "/api/v1/auth/login/provider",
        json={"phone": phone, "password": "ProviderPass1!"},
    )
    assert login_prov.status_code == 200, login_prov.text
    assert "provider" in login_prov.json()["roles"]

    wrong_role_pw = await client.post(
        "/api/v1/auth/login/customer",
        json={"phone": phone, "password": "ProviderPass1!"},
    )
    assert wrong_role_pw.status_code == 401


# ============================================================
#  GET /me
# ============================================================

@pytest.mark.asyncio
async def test_me_401_no_token(client):
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_401_invalid_token(client):
    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer totallyinvalidtoken"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_200_customer(customer_client):
    ac, cust = customer_client
    resp = await ac.get("/api/v1/auth/me")
    assert resp.status_code == 200
    body = resp.json()
    assert "userId" in body or "user_id" in body
    assert "roles" in body
    roles = body["roles"]
    assert "customer" in roles


# ============================================================
#  Logout
# ============================================================

@pytest.mark.asyncio
async def test_logout_200(customer_client):
    ac, _ = customer_client
    resp = await ac.post("/api/v1/auth/logout")
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("success") is True


@pytest.mark.asyncio
async def test_logout_requires_auth(client):
    resp = await client.post("/api/v1/auth/logout")
    assert resp.status_code == 401


# ============================================================
#  Session restore
# ============================================================

@pytest.mark.asyncio
async def test_session_restore_200(customer_client):
    ac, _ = customer_client
    resp = await ac.post("/api/v1/auth/session/restore")
    assert resp.status_code == 200
    body = resp.json()
    assert "accessToken" in body or "access_token" in body


@pytest.mark.asyncio
async def test_session_restore_requires_auth(client):
    resp = await client.post("/api/v1/auth/session/restore")
    assert resp.status_code == 401


# ============================================================
#  Delete account
# ============================================================

@pytest.mark.asyncio
async def test_delete_account_200(customer_client):
    ac, _ = customer_client
    resp = await ac.delete("/api/v1/auth/account")
    assert resp.status_code == 200
    body = resp.json()
    assert body.get("success") is True


@pytest.mark.asyncio
async def test_delete_account_requires_customer_role(client, seed_provider):
    """A provider-only user (no customer profile) gets 403."""
    prov, user_id, _, token = await seed_provider(phone="+251955000001")
    resp = await client.delete(
        "/api/v1/auth/account",
        headers={"Authorization": f"Bearer {token}"},
    )
    # Provider-only user has no customer profile → 403
    assert resp.status_code == 403


# ============================================================
#  OTP
# ============================================================

@pytest.mark.asyncio
async def test_send_otp_missing_recipient_422(client):
    resp = await client.post("/api/v1/auth/otp/send", json={})
    assert resp.status_code == 422


# ============================================================
#  Password Reset & Change
# ============================================================


@pytest.mark.asyncio
async def test_password_reset_by_phone_flow(client):
    """check-phone + otp/send + password/reset/phone updates password for target role."""
    mock_sms = MockSMSProvider()
    set_sms_provider(mock_sms)

    phone = "0944000077"
    signup_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "phone": phone,
            "password": "OldPassword1!",
            "firstName": "Reset",
            "lastName": "Tester",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text

    # Check phone requires matching role
    check_ok = await client.post(
        "/api/v1/auth/password/reset/check-phone",
        json={"phone": phone, "role": "customer"},
    )
    assert check_ok.status_code == 200
    assert check_ok.json()["success"] is True
    assert check_ok.json()["exists"] is True

    check_wrong_role = await client.post(
        "/api/v1/auth/password/reset/check-phone",
        json={"phone": phone, "role": "provider"},
    )
    assert check_wrong_role.status_code == 200
    assert check_wrong_role.json()["success"] is True
    assert check_wrong_role.json()["exists"] is False

    # Send OTP challenge
    otp_resp = await client.post("/api/v1/auth/otp/send", json={"phone": phone})
    assert otp_resp.status_code == 200
    verification_id = otp_resp.json()["verificationId"]
    code = mock_sms.dispatched_otps[-1]["code"]

    # Reset password
    reset_resp = await client.post(
        "/api/v1/auth/password/reset/phone",
        json={
            "phone": phone,
            "code": code,
            "newPassword": "NewPassword1!",
            "role": "customer",
            "verificationId": verification_id,
        },
    )
    assert reset_resp.status_code == 200, reset_resp.text

    # Old password fails, new password succeeds
    old_login = await client.post(
        "/api/v1/auth/login/customer",
        json={"phone": phone, "password": "OldPassword1!"},
    )
    assert old_login.status_code == 401

    new_login = await client.post(
        "/api/v1/auth/login/customer",
        json={"phone": phone, "password": "NewPassword1!"},
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_change_password_flow(client):
    """Authenticated user can change password and log in with the new password."""
    phone = "0944000088"
    signup_resp = await client.post(
        "/api/v1/auth/signup/provider",
        json={
            "phone": phone,
            "password": "StartPassword1!",
            "firstName": "Change",
            "lastName": "Tester",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    token = signup_resp.json()["accessToken"]
    headers = {"Authorization": f"Bearer {token}"}

    wrong_old = await client.post(
        "/api/v1/auth/password/change",
        headers=headers,
        json={"oldPassword": "WrongPassword1!", "newPassword": "UpdatedPassword1!"},
    )
    assert wrong_old.status_code == 401

    same_pw = await client.post(
        "/api/v1/auth/password/change",
        headers=headers,
        json={"oldPassword": "StartPassword1!", "newPassword": "StartPassword1!"},
    )
    assert same_pw.status_code == 422

    ok_resp = await client.post(
        "/api/v1/auth/password/change",
        headers=headers,
        json={"oldPassword": "StartPassword1!", "newPassword": "UpdatedPassword1!"},
    )
    assert ok_resp.status_code == 200

    new_login = await client.post(
        "/api/v1/auth/login/provider",
        json={"phone": phone, "password": "UpdatedPassword1!"},
    )
    assert new_login.status_code == 200


@pytest.mark.asyncio
async def test_refresh_token_rotation_flow(client):
    """POST /api/v1/auth/refresh rotates refresh token and rejects reused tokens."""
    signup_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "phone": "0944000066",
            "password": "RefreshPass1!",
            "firstName": "Refresh",
            "lastName": "Tester",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    first_refresh = signup_resp.json()["refreshToken"]

    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": first_refresh},
    )
    assert refresh_resp.status_code == 200, refresh_resp.text
    second_refresh = refresh_resp.json()["refreshToken"]
    assert second_refresh != first_refresh

    # Reusing the old refresh token returns 401
    reuse_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refreshToken": first_refresh},
    )
    assert reuse_resp.status_code == 401
