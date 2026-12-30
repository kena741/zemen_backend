"""
Integration tests: Admin endpoints (/api/v1/admin/*).

Covers:
  - Admin Auth: GET /admin/auth/me, POST /admin/auth/login
  - RBAC Roles: GET /admin/roles, POST /admin/roles
  - RBAC Users: GET /admin/admins, POST /admin/admins
  - Audit Logs: GET /admin/activity-logs, POST /admin/activity-logs
  - Operations: GET /admin/customers, GET /admin/providers, GET /admin/bookings
"""

from datetime import datetime, timedelta, timezone
import secrets
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.admin import Admin, AdminRole


# ---------------------------------------------------------------------------
# Admin Authentication
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_admin_me_unauthenticated_401(client: AsyncClient):
    resp = await client.get("/api/v1/admin/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_admin_me_customer_denied_403(customer_client):
    client, _ = customer_client
    resp = await client.get("/api/v1/admin/auth/me")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_admin_me_authenticated_200(admin_client):
    client, admin = admin_client
    resp = await client.get("/api/v1/admin/auth/me")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["adminId"] == str(admin.id)
    assert data["role"] == "superadmin"
    assert "*" in data["permissions"]


@pytest.mark.asyncio
async def test_admin_login_success(client: AsyncClient, seed_user, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    test_email = f"admin_login_{secrets.token_hex(4)}@example.com"
    user_id, plain_pw = await seed_user(email=test_email, password="AdminSecret123!")

    # Ensure role exists
    role = AdminRole(
        id=uuid4(),
        slug="ops_admin",
        name="Operations Admin",
        permissions=["*"],
        is_system=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(role)
    await db_session.flush()

    admin = Admin(
        id=uuid4(),
        user_id=user_id,
        full_name="Operations Lead",
        role="ops_admin",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(admin)
    await db_session.flush()

    login_resp = await client.post(
        "/api/v1/admin/auth/login",
        json={"email": test_email, "password": "AdminSecret123!"},
    )
    assert login_resp.status_code == 200
    data = login_resp.json()["data"]
    assert data["admin"]["email"] == test_email
    assert "access_token" in data["session"]


@pytest.mark.asyncio
async def test_admin_login_wrong_password_401(client: AsyncClient, seed_user, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    test_email = f"admin_wrong_{secrets.token_hex(4)}@example.com"
    user_id, _ = await seed_user(email=test_email, password="CorrectPassword1!")
    admin = Admin(id=uuid4(), user_id=user_id, full_name="Admin", role="superadmin", is_active=True, created_at=now, updated_at=now)
    db_session.add(admin)
    await db_session.flush()

    resp = await client.post(
        "/api/v1/admin/auth/login",
        json={"email": test_email, "password": "WrongPassword999!"},
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# RBAC Roles & Admins
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_and_create_admin_roles(admin_client):
    client, _ = admin_client

    # 1. List roles
    resp = await client.get("/api/v1/admin/roles")
    assert resp.status_code == 200
    roles = resp.json()["data"]
    assert len(roles) >= 1

    # 2. Create new role
    role_slug = f"support_lead_{secrets.token_hex(4)}"
    create_resp = await client.post(
        "/api/v1/admin/roles",
        json={
            "slug": role_slug,
            "name": "Customer Support Lead",
            "description": "Can manage tickets and view customers",
            "permissions": ["customers:read", "bookings:read"],
        },
    )
    assert create_resp.status_code == 201
    created_role = create_resp.json()["data"]
    assert created_role["slug"] == role_slug
    assert "customers:read" in created_role["permissions"]


@pytest.mark.asyncio
async def test_list_and_create_admin_users(admin_client, seed_user):
    client, _ = admin_client

    # 1. List admin accounts
    resp = await client.get("/api/v1/admin/admins")
    assert resp.status_code == 200
    users = resp.json()["data"]
    assert len(users) >= 1

    # 2. Create new admin account
    new_email = f"new_admin_{secrets.token_hex(4)}@example.com"
    create_resp = await client.post(
        "/api/v1/admin/admins",
        json={
            "email": new_email,
            "full_name": "New Sub Admin",
            "role": "superadmin",
            "password": "TempAdminPass123!",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()["data"]
    assert created["email"] == new_email
    assert created["fullName"] == "New Sub Admin"


# ---------------------------------------------------------------------------
# Activity & Audit Logs
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_audit_logs_create_and_list(admin_client):
    client, admin = admin_client

    # 1. Create audit log
    post_resp = await client.post(
        "/api/v1/admin/activity-logs",
        json={
            "action": "CONFIG_UPDATE",
            "resource_type": "setting",
            "resource_id": "payment",
            "summary": "Updated payment gateway settings",
            "metadata": {"changed_field": "currency"},
        },
    )
    assert post_resp.status_code == 200

    # 2. List audit logs
    list_resp = await client.get("/api/v1/admin/activity-logs")
    assert list_resp.status_code == 200
    logs = list_resp.json()["data"]
    assert len(logs) >= 1
    actions = [l["action"] for l in logs]
    assert "CONFIG_UPDATE" in actions


# ---------------------------------------------------------------------------
# Admin Operational Reads: Customers, Providers, Bookings
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_admin_list_customers(admin_client, seed_customer):
    client, _ = admin_client
    cust, _, _, _ = await seed_customer()

    resp = await client.get("/api/v1/admin/customers")
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) >= 1
    ids = [c["id"] for c in items]
    assert str(cust.id) in ids


@pytest.mark.asyncio
async def test_admin_list_providers(admin_client, seed_provider):
    client, _ = admin_client
    prov, _, _, _ = await seed_provider()

    resp = await client.get("/api/v1/admin/providers")
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) >= 1
    ids = [p["id"] for p in items]
    assert str(prov.id) in ids


@pytest.mark.asyncio
async def test_admin_list_bookings(admin_client, seed_booking):
    client, _ = admin_client
    bk = await seed_booking(status="pending")

    resp = await client.get("/api/v1/admin/bookings")
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) >= 1
    ids = [b["id"] for b in items]
    assert str(bk.id) in ids


@pytest.mark.asyncio
async def test_admin_provider_bookings_and_wallet_transactions_200(
    admin_client,
    seed_provider,
    seed_customer,
    seed_booking,
    db_session: AsyncSession,
):
    from decimal import Decimal
    from app.persistence.sqlalchemy.models.finance import WalletTransaction

    client, _ = admin_client
    prov, _, _, _ = await seed_provider()
    cust, _, _, _ = await seed_customer()

    # Two bookings for the same customer so repeatCustomers + stats are both exercised
    await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="completed",
        payment_status="payment_completed",
    )
    await seed_booking(
        provider_id=prov.id,
        customer_id=cust.id,
        status="pending",
        payment_status="pending_payment",
    )

    bk_resp = await client.get(f"/api/v1/admin/providers/{prov.id}/bookings")
    assert bk_resp.status_code == 200
    bk_body = bk_resp.json()
    assert len(bk_body["data"]) == 2
    assert bk_body["stats"]["totalBookings"] == 2
    assert bk_body["stats"]["completedBookings"] == 1
    assert len(bk_body["repeatCustomers"]) == 1
    assert bk_body["repeatCustomers"][0]["hireCount"] == 2

    # Wallet transaction for the provider
    db_session.add(
        WalletTransaction(
            id=uuid4(),
            provider_id=prov.id,
            amount=Decimal("100.00"),
            is_credit=True,
            note="Test credit",
            created_date=datetime.now(timezone.utc),
        )
    )
    await db_session.flush()

    wallet_resp = await client.get(f"/api/v1/admin/providers/{prov.id}/wallet-transactions")
    assert wallet_resp.status_code == 200
    wallet_body = wallet_resp.json()
    assert len(wallet_body["data"]) == 1
    assert wallet_body["stats"]["count"] == 1
    assert wallet_body["stats"]["ledgerNet"] == 100.0

    cust_wallet_resp = await client.get(f"/api/v1/admin/customers/{cust.id}/wallet-transactions")
    assert cust_wallet_resp.status_code == 200
    assert cust_wallet_resp.json()["stats"]["count"] == 0


@pytest.mark.asyncio
async def test_admin_and_public_coupons_crud_lifecycle(admin_client):
    client, _ = admin_client

    payload = {
        "title": "nmnm",
        "code": "NMNNMMN",
        "amount": 1,
        "minAmount": 23,
        "active": True,
        "isPrivate": False,
        "isFix": False,
        "expiredAt": None,
    }
    create_resp = await client.post("/api/v1/admin/coupons", json=payload)
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()["data"]
    coupon_id = created["id"]
    assert created["title"] == "nmnm"
    assert created["code"] == "NMNNMMN"
    assert float(created["amount"]) == 1.0
    assert float(created["minAmount"]) == 23.0
    assert created["active"] is True
    assert created["isPrivate"] is False
    assert created["isFix"] is False
    assert created["expiredAt"] is None
    assert created["createdAt"] is not None
    assert created["updatedAt"] is not None
    initial_updated_at = created["updatedAt"]

    # Duplicate code returns 409
    dup_resp = await client.post("/api/v1/admin/coupons", json=payload)
    assert dup_resp.status_code == 409

    # Admin list
    list_resp = await client.get("/api/v1/admin/coupons")
    assert list_resp.status_code == 200
    assert any(c["id"] == coupon_id and c["code"] == "NMNNMMN" for c in list_resp.json()["data"])

    # Public catalog & config endpoints
    cat_list = await client.get("/api/v1/catalog/coupons")
    assert cat_list.status_code == 200
    assert any(c["code"] == "NMNNMMN" for c in cat_list.json())

    cat_by_code = await client.get("/api/v1/catalog/coupons/by-code/NMNNMMN")
    assert cat_by_code.status_code == 200
    assert cat_by_code.json()["code"] == "NMNNMMN"

    cfg_list = await client.get("/api/v1/config/coupons")
    assert cfg_list.status_code == 200
    assert any(c["code"] == "NMNNMMN" for c in cfg_list.json())

    # Admin patch (including empty body guard and actual update)
    empty_patch = await client.patch(f"/api/v1/admin/coupons/{coupon_id}", json={})
    assert empty_patch.status_code == 200

    patch_resp = await client.patch(
        f"/api/v1/admin/coupons/{coupon_id}",
        json={"title": "Updated Coupon", "amount": 5, "active": False},
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()["data"]
    assert patched["title"] == "Updated Coupon"
    assert float(patched["amount"]) == 5.0
    assert patched["active"] is False
    assert patched["updatedAt"] >= initial_updated_at

    # Admin delete
    del_resp = await client.delete(f"/api/v1/admin/coupons/{coupon_id}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"ok": True}

    after_del = await client.patch(f"/api/v1/admin/coupons/{coupon_id}", json={"active": True})
    assert after_del.status_code == 404


@pytest.mark.asyncio
async def test_admin_withdrawal_deducts_on_approval_and_refunds_on_reject(
    client: AsyncClient,
    admin_client,
    seed_provider,
    db_session: AsyncSession,
):
    from decimal import Decimal
    from sqlalchemy import select
    from app.persistence.sqlalchemy.models.identity import Provider

    a_client, _ = admin_client
    prov, _, _, p_token = await seed_provider()
    p_headers = {"Authorization": f"Bearer {p_token}"}

    prov_row = (
        await db_session.execute(select(Provider).where(Provider.id == prov.id))
    ).scalar_one()
    prov_row.wallet_amount = Decimal("1000.00")
    await db_session.flush()

    # 1. Provider submits withdrawal #1 (300.00) -> pending, balance stays 1000.00
    w1_resp = await client.post(
        "/api/v1/wallet/withdrawals",
        json={"amount": 300.0, "note": "First payout"},
        headers=p_headers,
    )
    assert w1_resp.status_code == 201, w1_resp.text
    w1_id = w1_resp.json()["id"]

    await db_session.refresh(prov_row)
    assert Decimal(prov_row.wallet_amount) == Decimal("1000.00")

    # 2. Admin approves withdrawal #1 -> balance deducted once to 700.00
    app_resp = await a_client.post(
        "/api/v1/admin/finance/payouts/review",
        json={"withdrawalId": w1_id, "action": "approve", "adminNote": "Approved"},
    )
    assert app_resp.status_code == 200, app_resp.text
    assert app_resp.json()["data"]["paymentStatus"] == "approved"

    await db_session.refresh(prov_row)
    assert Decimal(prov_row.wallet_amount) == Decimal("700.00")

    # 3. Provider cannot cancel an already-approved withdrawal (409)
    cancel_app = await client.post(
        f"/api/v1/wallet/withdrawals/{w1_id}/cancel", headers=p_headers
    )
    assert cancel_app.status_code == 409

    # 4. Admin rejects approved withdrawal #1 -> balance refunded back to 1000.00
    rej_resp = await a_client.post(
        "/api/v1/admin/finance/payouts/review",
        json={"withdrawalId": w1_id, "action": "reject", "rejectionReason": "Bad bank info"},
    )
    assert rej_resp.status_code == 200, rej_resp.text
    assert rej_resp.json()["data"]["paymentStatus"] == "rejected"

    await db_session.refresh(prov_row)
    assert Decimal(prov_row.wallet_amount) == Decimal("1000.00")

    # 5. Provider submits withdrawal #2 (400.00), admin approves (600.00) then completes -> no double deduction
    w2_resp = await client.post(
        "/api/v1/wallet/withdrawals",
        json={"amount": 400.0, "note": "Second payout"},
        headers=p_headers,
    )
    assert w2_resp.status_code == 201
    w2_id = w2_resp.json()["id"]

    app2 = await a_client.post(
        "/api/v1/admin/finance/payouts/review",
        json={"withdrawalId": w2_id, "action": "approve"},
    )
    assert app2.status_code == 200
    comp2 = await a_client.post(
        "/api/v1/admin/finance/payouts/complete",
        json={"withdrawalId": w2_id, "adminNote": "Paid"},
    )
    assert comp2.status_code == 200
    assert comp2.json()["data"]["paymentStatus"] == "completed"

    await db_session.refresh(prov_row)
    assert Decimal(prov_row.wallet_amount) == Decimal("600.00")


@pytest.mark.asyncio
async def test_admin_delete_provider_allows_resignup_customer_and_provider(
    client: AsyncClient,
    seed_admin,
    db_session: AsyncSession,
):
    from sqlalchemy import select
    from app.persistence.sqlalchemy.models.users import User

    _, _, _, admin_token = await seed_admin()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    email = f"reprov_{secrets.token_hex(4)}@example.com"

    signup_resp = await client.post(
        "/api/v1/auth/signup/provider",
        json={
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "firstName": "Deleted",
            "lastName": "Provider",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    prov_id = signup_resp.json()["providerId"]
    user_id = signup_resp.json()["user"]["id"]

    del_resp = await client.delete(
        f"/api/v1/admin/providers/{prov_id}",
        headers=admin_headers,
    )
    assert del_resp.status_code == 200, del_resp.text

    user_row = (
        await db_session.execute(select(User).where(User.id == user_id))
    ).scalar_one()
    assert user_row.deleted_at is not None
    assert user_row.is_active is False

    # User can sign up again as customer or provider with the same email & phone
    cust_signup = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "firstName": "New",
            "lastName": "Customer",
        },
    )
    assert cust_signup.status_code == 201, cust_signup.text

    prov_resignup = await client.post(
        "/api/v1/auth/signup/provider",
        json={
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "firstName": "New",
            "lastName": "Provider",
        },
    )
    assert prov_resignup.status_code == 201, prov_resignup.text


@pytest.mark.asyncio
async def test_admin_delete_admin_created_provider_allows_customer_signup(
    client: AsyncClient,
    seed_admin,
):
    _, _, _, admin_token = await seed_admin()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    email = f"admprov_{secrets.token_hex(4)}@example.com"

    create_resp = await client.post(
        "/api/v1/admin/providers",
        json={
            "firstName": "Admin",
            "lastName": "Created",
            "email": email,
            "phone": phone,
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    prov_id = create_resp.json()["data"]["id"]

    del_resp = await client.delete(
        f"/api/v1/admin/providers/{prov_id}",
        headers=admin_headers,
    )
    assert del_resp.status_code == 200, del_resp.text

    cust_signup = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "firstName": "Now",
            "lastName": "Customer",
        },
    )
    assert cust_signup.status_code == 201, cust_signup.text


@pytest.mark.asyncio
async def test_admin_delete_converted_provider_preserves_shared_customer_user(
    admin_client,
    seed_customer,
    db_session: AsyncSession,
):
    from sqlalchemy import select
    from app.persistence.sqlalchemy.models.users import User

    client, _ = admin_client
    cust, user_id, _, _ = await seed_customer()

    conv_resp = await client.post(f"/api/v1/admin/customers/{cust.id}/convert-to-provider")
    assert conv_resp.status_code == 200, conv_resp.text
    prov_id = conv_resp.json()["data"]["id"]

    del_resp = await client.delete(f"/api/v1/admin/providers/{prov_id}")
    assert del_resp.status_code == 200, del_resp.text

    user_row = (
        await db_session.execute(select(User).where(User.id == user_id))
    ).scalar_one()
    assert user_row.deleted_at is None
    assert user_row.is_active is True


@pytest.mark.asyncio
async def test_admin_delete_customer_allows_resignup_customer(
    client: AsyncClient,
    seed_admin,
    db_session: AsyncSession,
):
    from sqlalchemy import select
    from app.persistence.sqlalchemy.models.users import User

    _, _, _, admin_token = await seed_admin()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    email = f"recust_{secrets.token_hex(4)}@example.com"

    signup_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "firstName": "Deleted",
            "lastName": "Customer",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    cust_id = signup_resp.json()["customerId"]
    user_id = signup_resp.json()["user"]["id"]

    del_resp = await client.delete(
        f"/api/v1/admin/customers/{cust_id}",
        headers=admin_headers,
    )
    assert del_resp.status_code == 200, del_resp.text

    user_row = (
        await db_session.execute(select(User).where(User.id == user_id))
    ).scalar_one()
    assert user_row.deleted_at is not None
    assert user_row.is_active is False

    resignup_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "phone": phone,
            "password": "Password123!",
            "firstName": "Restored",
            "lastName": "Customer",
        },
    )
    assert resignup_resp.status_code == 201, resignup_resp.text


@pytest.mark.asyncio
async def test_admin_create_customer_with_admin_note_and_phone_normalization(
    admin_client,
    db_session: AsyncSession,
):
    from sqlalchemy import select
    from app.persistence.sqlalchemy.models.users import User

    client, _ = admin_client
    suffix = secrets.randbelow(90000000) + 10000000
    local_phone = f"09{suffix}"
    expected_phone = f"+2519{suffix}"

    resp = await client.post(
        "/api/v1/admin/customers",
        json={
            "firstName": "Selam",
            "lastName": "Tesfaye",
            "phone": local_phone,
            "email": "",
            "adminNote": "VIP walk-in customer",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    data = body["data"]
    assert data["firstName"] == "Selam"
    assert data["lastName"] == "Tesfaye"
    assert data["phone"] == expected_phone
    assert data["email"] is None
    assert data["adminNote"] == "VIP walk-in customer"
    assert data["signupSource"] == "admin"
    assert body["temporaryPassword"]

    user_row = (
        await db_session.execute(select(User).where(User.id == data["userId"]))
    ).scalar_one()
    assert user_row.role == "customer"
    assert user_row.phone == expected_phone

    # Duplicate phone returns 409
    dup_resp = await client.post(
        "/api/v1/admin/customers",
        json={
            "firstName": "Selam",
            "lastName": "Duplicate",
            "phone": expected_phone,
        },
    )
    assert dup_resp.status_code == 409

    # Created customer appears in GET /api/v1/admin/customers with adminNote
    list_resp = await client.get("/api/v1/admin/customers")
    assert list_resp.status_code == 200
    matched = [c for c in list_resp.json()["data"] if c["id"] == data["id"]]
    assert len(matched) == 1
    assert matched[0]["adminNote"] == "VIP walk-in customer"


@pytest.mark.asyncio
async def test_admin_register_lead_customer_succeeds_without_fk_error(
    admin_client,
    db_session: AsyncSession,
):
    from sqlalchemy import select
    from app.core.sms.provider import MockSMSProvider, get_sms_provider, set_sms_provider
    from app.persistence.sqlalchemy.models.users import User

    client, _ = admin_client
    suffix = secrets.randbelow(90000000) + 10000000
    local_phone = f"09{suffix}"
    expected_phone = f"+2519{suffix}"

    bulk_resp = await client.post(
        "/api/v1/admin/customers/bulk-leads",
        json={
            "leads": [
                {
                    "firstName": "Lead",
                    "lastName": "Customer",
                    "phone": local_phone,
                    "adminNote": "From trade show",
                }
            ]
        },
    )
    assert bulk_resp.status_code == 200, bulk_resp.text
    lead_id = bulk_resp.json()["created"][0]["id"]

    prev_provider = get_sms_provider()
    mock_sms = MockSMSProvider()
    set_sms_provider(mock_sms)
    try:
        reg_resp = await client.post(
            f"/api/v1/admin/customers/{lead_id}/register",
            json={},
        )
        assert reg_resp.status_code == 200, reg_resp.text
        reg_body = reg_resp.json()
        temp_pwd = reg_body["temporaryPassword"]
        assert reg_body["sms"] == {"sent": True, "recipient": expected_phone}
        assert len(mock_sms.dispatched_messages) == 1
        assert mock_sms.dispatched_messages[0] == {
            "recipient": expected_phone,
            "message": (
                "ሰላም Lead! የ Zemen Service አገልግሎት ፈላጊ አካውንትዎ ተከፍቷል። "
                f"በስልክ ቁጥርዎ እና በዚህ ጊዜያዊ የይለፍ ቃል ይግቡ፦ {temp_pwd}"
            ),
        }
        user_id = reg_body["data"]["user_id"]
        user_row = (
            await db_session.execute(select(User).where(User.id == user_id))
        ).scalar_one()
        assert user_row.role == "customer"
    finally:
        set_sms_provider(prev_provider)


@pytest.mark.asyncio
async def test_admin_providers_openapi_schemas_are_typed(client: AsyncClient):
    from app.api import create_app

    spec = create_app().openapi()
    checked = 0
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            if "admin-providers" not in op.get("tags", []):
                continue
            checked += 1
            resp = op["responses"].get("200") or op["responses"].get("201")
            assert resp is not None, f"Missing success response on {method.upper()} {path}"
            schema = resp["content"]["application/json"]["schema"]
            if path.endswith("/providers/service-counts"):
                assert schema.get("type") == "object"
            else:
                assert "$ref" in schema, f"Missing $ref response schema on {method.upper()} {path}: {schema}"

            if method.lower() in ("post", "put", "patch"):
                if path.endswith("/document-deliveries/{delivery_id}/approve"):
                    assert "requestBody" not in op
                else:
                    req_schema = op["requestBody"]["content"]["application/json"]["schema"]
                    assert "$ref" in req_schema, f"Missing $ref request schema on {method.upper()} {path}: {req_schema}"

    assert checked == 26


@pytest.mark.asyncio
async def test_admin_providers_typed_endpoints_flow(
    admin_client,
    seed_customer,
    seed_provider,
    db_session: AsyncSession,
):
    from sqlalchemy import select
    from app.persistence.sqlalchemy.models.users import User

    client, _ = admin_client
    cust, _, _, _ = await seed_customer()

    suffix = secrets.randbelow(90000000) + 10000000
    local_phone = f"09{suffix}"
    expected_phone = f"+2519{suffix}"

    # 1. Create provider with adminNote, empty email, local phone
    create_resp = await client.post(
        "/api/v1/admin/providers",
        json={
            "firstName": "Biruk",
            "lastName": "Tadesse",
            "phoneNumber": local_phone,
            "email": "",
            "adminNote": "Verified at office",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    prov_id = created["data"]["id"]
    assert created["data"]["phoneNumber"] == expected_phone
    assert created["data"]["adminNote"] == "Verified at office"
    assert created["sms"]["recipient"] == expected_phone
    assert created["sms"]["sent"] is False

    user_row = (
        await db_session.execute(select(User).where(User.id == created["data"]["userId"]))
    ).scalar_one()
    assert user_row.role == "provider"

    # 2. Patch and get company profile
    patch_comp = await client.patch(
        f"/api/v1/admin/providers/{prov_id}/company",
        json={
            "companyName": "Biruk Plumbing PLC",
            "companyVerificationStatus": "approved",
            "profileBio": "Licensed plumbing services",
        },
    )
    assert patch_comp.status_code == 200, patch_comp.text
    comp_data = patch_comp.json()["data"]
    assert comp_data["company"]["companyName"] == "Biruk Plumbing PLC"
    assert comp_data["verification"]["status"] == "approved"

    get_comp = await client.get(f"/api/v1/admin/providers/{prov_id}/company")
    assert get_comp.status_code == 200, get_comp.text
    assert get_comp.json()["data"]["company"]["profileBio"] == "Licensed plumbing services"

    # 3. Log past hire + update hire follow-up note
    past_date = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    hire_resp = await client.post(
        f"/api/v1/admin/providers/{prov_id}/bookings",
        json={
            "customerId": str(cust.id),
            "bookingDate": past_date,
            "amount": 1200.0,
            "note": "Pipe repair",
            "adminNote": "Initial note",
        },
    )
    assert hire_resp.status_code == 200, hire_resp.text
    booking_id = hire_resp.json()["data"]["id"]
    assert hire_resp.json()["data"]["amount"] == 1200.0

    note_resp = await client.patch(
        f"/api/v1/admin/providers/{prov_id}/bookings",
        json={
            "bookingId": booking_id,
            "adminNote": "Followed up with customer",
        },
    )
    assert note_resp.status_code == 200, note_resp.text
    assert note_resp.json()["data"]["followUp"] == "Followed up with customer"

    # 4. Activation payment: manual -> verify -> reconcile
    act_resp = await client.post(
        "/api/v1/admin/activate-payment",
        json={
            "providerId": prov_id,
            "mode": "manual",
            "feeAmount": 500.0,
            "note": "Cash at desk",
        },
    )
    assert act_resp.status_code == 200, act_resp.text
    assert act_resp.json()["status"] == "success"
    assert act_resp.json()["mode"] == "manual"

    ver_resp = await client.post(
        "/api/v1/admin/activate-payment/verify",
        json={"providerId": prov_id},
    )
    assert ver_resp.status_code == 200, ver_resp.text
    assert ver_resp.json()["already_paid"] is True

    rec_resp = await client.post(
        "/api/v1/admin/activate-payment/reconcile",
        json={"providerId": prov_id, "feeAmount": 500.0, "note": "Reconciled"},
    )
    assert rec_resp.status_code == 200, rec_resp.text
    assert rec_resp.json()["status"] == "reconciled"

    # 5. Push readiness
    push_ready = await client.get(f"/api/v1/admin/push/providers/{prov_id}")
    assert push_ready.status_code == 200, push_ready.text
    assert push_ready.json()["fcmRegistered"] is False

    # 6. Delete provider (provider without bookings)
    prov_to_delete, _, _, _ = await seed_provider()
    del_resp = await client.delete(f"/api/v1/admin/providers/{prov_to_delete.id}")
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json() == {"ok": True}


@pytest.mark.asyncio
async def test_admin_create_customer_sends_password_sms(
    client: AsyncClient,
    seed_admin,
):
    from app.core.sms.provider import MockSMSProvider, get_sms_provider, set_sms_provider

    _, _, _, admin_token = await seed_admin()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    prev_provider = get_sms_provider()
    mock_sms = MockSMSProvider()
    set_sms_provider(mock_sms)
    try:
        suffix = secrets.randbelow(90000000) + 10000000
        local_phone = f"09{suffix}"
        expected_phone = f"+2519{suffix}"

        resp = await client.post(
            "/api/v1/admin/customers",
            json={
                "firstName": "Hanna",
                "lastName": "Bekele",
                "phone": local_phone,
                "adminNote": "Created with SMS",
            },
            headers=admin_headers,
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        temp_pwd = body["temporaryPassword"]
        assert body["sms"] == {"sent": True, "recipient": expected_phone, "error": None}
        assert len(mock_sms.dispatched_messages) == 1
        assert mock_sms.dispatched_messages[0]["recipient"] == expected_phone
        assert mock_sms.dispatched_messages[0]["message"] == (
            "ሰላም Hanna! የ Zemen Service አገልግሎት ፈላጊ አካውንትዎ ተከፍቷል። "
            f"በስልክ ቁጥርዎ እና በዚህ ጊዜያዊ የይለፍ ቃል ይግቡ፦ {temp_pwd}"
        )

        # Customer can log in using the password dispatched via SMS
        login_resp = await client.post(
            "/api/v1/auth/login/customer",
            json={"phone": expected_phone, "password": temp_pwd},
        )
        assert login_resp.status_code == 200, login_resp.text
    finally:
        set_sms_provider(prev_provider)


@pytest.mark.asyncio
async def test_admin_send_temporary_password_sms_and_502_on_failure(
    client: AsyncClient,
    seed_admin,
    seed_user,
):
    from unittest.mock import AsyncMock, MagicMock
    from app.core.sms.provider import MockSMSProvider, get_sms_provider, set_sms_provider

    _, _, _, admin_token = await seed_admin()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    phone = f"+2519{secrets.randbelow(90000000) + 10000000}"
    email = f"temppwd_{secrets.token_hex(4)}@example.com"
    old_password = "OldPassword123!"

    signup_resp = await client.post(
        "/api/v1/auth/signup/customer",
        json={
            "email": email,
            "phone": phone,
            "password": old_password,
            "firstName": "Mekdes",
            "lastName": "Girma",
        },
    )
    assert signup_resp.status_code == 201, signup_resp.text
    user_id = signup_resp.json()["user"]["id"]
    old_refresh = signup_resp.json()["refreshToken"]

    prev_provider = get_sms_provider()
    mock_sms = MockSMSProvider()
    set_sms_provider(mock_sms)
    try:
        # 1. Admin generates and sends a new temporary password via SMS
        reset_resp = await client.post(
            f"/api/v1/admin/users/{user_id}/send-temporary-password",
            headers=admin_headers,
        )
        assert reset_resp.status_code == 200, reset_resp.text
        reset_body = reset_resp.json()
        new_pwd = reset_body["temporaryPassword"]
        assert new_pwd != old_password
        assert reset_body["ok"] is True
        assert reset_body["userId"] == user_id
        assert reset_body["sms"] == {"sent": True, "recipient": phone, "error": None}
        assert len(mock_sms.dispatched_messages) == 1
        assert new_pwd in mock_sms.dispatched_messages[0]["message"]
        assert "Mekdes" in mock_sms.dispatched_messages[0]["message"]

        # Old password fails, new password succeeds, prior refresh token is revoked
        old_login = await client.post(
            "/api/v1/auth/login/customer",
            json={"phone": phone, "password": old_password},
        )
        assert old_login.status_code == 401

        new_login = await client.post(
            "/api/v1/auth/login/customer",
            json={"phone": phone, "password": new_pwd},
        )
        assert new_login.status_code == 200, new_login.text

        restore_resp = await client.post(
            "/api/v1/auth/session/restore",
            json={"refreshToken": old_refresh},
        )
        assert restore_resp.status_code == 401

        # 2. SMS gateway failure returns 502 and leaves current password intact
        failing_sms = MagicMock()
        failing_sms.send_sms = AsyncMock(return_value=False)
        set_sms_provider(failing_sms)

        fail_resp = await client.post(
            f"/api/v1/admin/users/{user_id}/send-temporary-password",
            headers=admin_headers,
        )
        assert fail_resp.status_code == 502

        still_works = await client.post(
            "/api/v1/auth/login/customer",
            json={"phone": phone, "password": new_pwd},
        )
        assert still_works.status_code == 200

        # 3. Unknown user -> 404
        missing_resp = await client.post(
            f"/api/v1/admin/users/{uuid4()}/send-temporary-password",
            headers=admin_headers,
        )
        assert missing_resp.status_code == 404

        # 4. User without phone -> 400
        no_phone_uid, _ = await seed_user(phone="", email=f"nophone_{secrets.token_hex(4)}@example.com")
        no_phone_resp = await client.post(
            f"/api/v1/admin/users/{no_phone_uid}/send-temporary-password",
            headers=admin_headers,
        )
        assert no_phone_resp.status_code == 400
    finally:
        set_sms_provider(prev_provider)


@pytest.mark.asyncio
async def test_admin_internal_documents_e2e_crud_and_upload(
    admin_client,
    db_session: AsyncSession,
):
    from unittest.mock import AsyncMock, patch
    from app.persistence.sqlalchemy.models.document import AdminDocument

    client, _ = admin_client

    with patch(
        "app.core.storage.gcs.GCSStorageService.upload_bytes_async",
        new_callable=AsyncMock,
        return_value="https://storage.googleapis.com/admin-documents/library/uploaded.pdf",
    ) as mock_upload, patch(
        "app.core.storage.gcs.GCSStorageService.generate_signed_url_async",
        new_callable=AsyncMock,
        return_value="https://storage.googleapis.com/admin-documents/library/signed.pdf?X-Goog-Signature=abc",
    ) as mock_sign, patch(
        "app.core.storage.gcs.GCSStorageService.delete_file_async",
        new_callable=AsyncMock,
        return_value=True,
    ) as mock_del_file:
        # 1. Multipart PDF upload
        upload_resp = await client.post(
            "/api/v1/admin/internal-documents",
            data={"title": "Provider Code of Conduct", "category": "policy"},
            files={"file": ("conduct.pdf", b"%PDF-1.4 sample content", "application/pdf")},
        )
        assert upload_resp.status_code == 201, upload_resp.text
        created = upload_resp.json()["document"]
        doc_id = created["id"]
        assert created["title"] == "Provider Code of Conduct"
        assert created["category"] == "policy"
        assert created["fileName"] == "conduct.pdf"
        assert created["storagePath"].startswith("library/")
        assert created["storagePath"].endswith(".pdf")
        assert created["previewUrl"] == (
            "https://storage.googleapis.com/admin-documents/library/signed.pdf?X-Goog-Signature=abc"
        )
        mock_upload.assert_awaited_once()
        mock_sign.assert_awaited()

        # 2. JSON create (backward-compatible)
        json_resp = await client.post(
            "/api/v1/admin/internal-documents",
            json={
                "title": "Service Agreement",
                "category": "agreement",
                "fileName": "agreement.pdf",
                "storagePath": "library/agreement.pdf",
            },
        )
        assert json_resp.status_code == 201, json_resp.text
        json_doc_id = json_resp.json()["document"]["id"]

        # 3. List internal documents
        list_resp = await client.get("/api/v1/admin/internal-documents")
        assert list_resp.status_code == 200, list_resp.text
        docs = list_resp.json()["documents"]
        ids = [d["id"] for d in docs]
        assert doc_id in ids
        assert json_doc_id in ids

        # 4. Get by ID + 404 on unknown
        get_resp = await client.get(f"/api/v1/admin/internal-documents/{doc_id}")
        assert get_resp.status_code == 200, get_resp.text
        assert get_resp.json()["document"]["id"] == doc_id

        missing_resp = await client.get(f"/api/v1/admin/internal-documents/{uuid4()}")
        assert missing_resp.status_code == 404

        # 5. Delete removes DB record and GCS object
        del_resp = await client.delete(f"/api/v1/admin/internal-documents/{doc_id}")
        assert del_resp.status_code == 200, del_resp.text
        assert del_resp.json() == {"ok": True}
        mock_del_file.assert_awaited_once()

        after_del = await client.get(f"/api/v1/admin/internal-documents/{doc_id}")
        assert after_del.status_code == 404

        # Verify DB row is actually gone
        from uuid import UUID

        row = await db_session.get(AdminDocument, UUID(json_doc_id))
        assert row is not None
        deleted_row = await db_session.get(AdminDocument, UUID(doc_id))
        assert deleted_row is None


@pytest.mark.asyncio
async def test_admin_document_types_e2e_crud(admin_client):
    client, _ = admin_client

    create_resp = await client.post(
        "/api/v1/admin/documents",
        json={"name": "Trade Certificate", "active": True, "description": "Trade license"},
    )
    assert create_resp.status_code == 201, create_resp.text
    doc = create_resp.json()["data"]
    doc_id = doc["id"]
    assert doc["name"] == "Trade Certificate"

    patch_resp = await client.patch(
        f"/api/v1/admin/documents/{doc_id}",
        json={"name": "Updated Trade Certificate", "active": False},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["data"]["name"] == "Updated Trade Certificate"
    assert patch_resp.json()["data"]["active"] is False

    del_resp = await client.delete(f"/api/v1/admin/documents/{doc_id}")
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json() == {"ok": True}
