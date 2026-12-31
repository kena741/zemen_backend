"""
Integration tests: /api/v1/config endpoints.

Covers:
  - GET /api/v1/config/banners
  - GET /api/v1/config/taxes
  - GET /api/v1/config/coupons
  - GET /api/v1/config/currencies
  - GET /api/v1/config/currency
  - GET /api/v1/config/languages
  - GET /api/v1/config/settings/{setting_id}
  - GET /api/v1/config/mobile/{app_key}
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.persistence.sqlalchemy.models.config import (
    AppSetting,
    Banner,
    CountryTax,
    Coupon,
    Currency,
    Language,
    MobileAppConfig,
)


@pytest.mark.asyncio
async def test_list_banners_empty(client: AsyncClient):
    resp = await client.get("/api/v1/config/banners")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_banners_active_filter(client: AsyncClient, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    b1 = Banner(banner_name="Active Banner", image="https://example.com/b1.jpg", active=True, created_at=now)
    b2 = Banner(banner_name="Inactive Banner", image="https://example.com/b2.jpg", active=False, created_at=now)
    db_session.add_all([b1, b2])
    await db_session.flush()

    # Default activeOnly=True
    resp = await client.get("/api/v1/config/banners")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["bannerName"] == "Active Banner"

    # activeOnly=False
    resp_all = await client.get("/api/v1/config/banners", params={"activeOnly": "false"})
    assert resp_all.status_code == 200
    assert len(resp_all.json()) == 2


@pytest.mark.asyncio
async def test_list_taxes_filter(client: AsyncClient, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    t1 = CountryTax(name="VAT", country="ET", value=Decimal("15.0"), is_fix=False, active=True, created_at=now)
    t2 = CountryTax(name="Old Tax", country="ET", value=Decimal("2.0"), is_fix=True, active=False, created_at=now)
    db_session.add_all([t1, t2])
    await db_session.flush()

    resp = await client.get("/api/v1/config/taxes")
    assert resp.status_code == 200
    taxes = resp.json()
    assert len(taxes) == 1
    assert taxes[0]["name"] == "VAT"

    resp_all = await client.get("/api/v1/config/taxes", params={"activeOnly": "false"})
    assert resp_all.status_code == 200
    assert len(resp_all.json()) == 2


@pytest.mark.asyncio
async def test_list_coupons_public_only(client: AsyncClient, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    c1 = Coupon(title="SUMMER10", code="SUMMER10", amount=Decimal("10.0"), is_private=False, active=True, created_at=now)
    c2 = Coupon(title="PRIVATEVIP", code="PRIVATEVIP", amount=Decimal("50.0"), is_private=True, active=True, created_at=now)
    db_session.add_all([c1, c2])
    await db_session.flush()

    resp = await client.get("/api/v1/config/coupons")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["code"] == "SUMMER10"


@pytest.mark.asyncio
async def test_list_and_get_active_currency(client: AsyncClient, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    c_etb = Currency(name="Ethiopian Birr", symbol="Br", active=True, created_at=now)
    c_usd = Currency(name="US Dollar", symbol="$", active=False, created_at=now)
    db_session.add_all([c_etb, c_usd])
    await db_session.flush()

    # Active currencies
    resp = await client.get("/api/v1/config/currencies")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    names = [c["name"] for c in data]
    assert "Ethiopian Birr" in names

    # Single active currency
    curr_resp = await client.get("/api/v1/config/currency")
    assert curr_resp.status_code == 200
    curr = curr_resp.json()
    assert curr is not None
    assert curr["name"] == "Ethiopian Birr"


@pytest.mark.asyncio
async def test_list_languages(client: AsyncClient, db_session: AsyncSession):
    l1 = Language(id=uuid4(), name="Amharic", code="am", active=True)
    l2 = Language(id=uuid4(), name="English", code="en", active=True)
    db_session.add_all([l1, l2])
    await db_session.flush()

    resp = await client.get("/api/v1/config/languages")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 2
    codes = [lang["code"] for lang in data]
    assert "am" in codes
    assert "en" in codes


@pytest.mark.asyncio
async def test_get_app_setting_with_secret_redaction(client: AsyncClient, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    setting = AppSetting(
        id="payment",
        data={
            "chapa_public_key": "CHAPUBK_TEST-12345",
            "chapa_secret_key": "CHASECK_TEST-SECRET999",
            "currency": "ETB",
        },
        updated_at=now,
    )
    db_session.add(setting)
    await db_session.flush()

    resp = await client.get("/api/v1/config/settings/payment")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == "payment"
    # Secret must be redacted
    assert "chapa_secret_key" not in data["data"]
    assert data["data"]["chapa_public_key"] == "CHAPUBK_TEST-12345"
    assert data["data"]["currency"] == "ETB"


@pytest.mark.asyncio
async def test_admin_settings_filter_by_ids_public_and_redacted(
    client: AsyncClient, db_session: AsyncSession
):
    now = datetime.now(timezone.utc)
    db_session.add_all(
        [
            AppSetting(
                id="payment",
                data={
                    "chapa": {
                        "enable": True,
                        "isActive": True,
                        "isSandbox": True,
                        "publicKey": "CHAPUBK_TEST-12345",
                        "secretKey": "CHASECK_TEST-SECRET999",
                    },
                    "telebirr": {"enable": False},
                },
                updated_at=now,
            ),
            AppSetting(
                id="commission_tiers",
                data={"bands": [{"fee": 500, "maxGross": 10000}], "currency": "ETB"},
                updated_at=now,
            ),
            AppSetting(
                id="constant",
                data={"minimum_amount_withdraw": "15"},
                updated_at=now,
            ),
        ]
    )
    await db_session.flush()

    # Single id filter (public / non-admin caller)
    resp = await client.get("/api/v1/admin/settings?id=payment")
    assert resp.status_code == 200
    body = resp.json()
    assert list(body.keys()) == ["paymentSettings"]
    assert body["paymentSettings"]["chapa"]["enable"] is True
    assert body["paymentSettings"]["chapa"]["isActive"] is True
    assert body["paymentSettings"]["chapa"]["publicKey"] == "CHAPUBK_TEST-12345"
    assert "secretKey" not in body["paymentSettings"]["chapa"]
    assert body["paymentSettings"]["telebirr"] == {"enable": False}

    # Multiple comma-separated ids filter
    resp_multi = await client.get("/api/v1/admin/settings?ids=payment,commission_tiers")
    assert resp_multi.status_code == 200
    body_multi = resp_multi.json()
    assert set(body_multi.keys()) == {"paymentSettings", "commissionTiers"}
    assert body_multi["commissionTiers"]["currency"] == "ETB"


@pytest.mark.asyncio
async def test_get_app_setting_404(client: AsyncClient):
    resp = await client.get("/api/v1/config/settings/nonexistent_setting")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_mobile_config_when_present(client: AsyncClient, db_session: AsyncSession):
    now = datetime.now(timezone.utc)
    cfg = MobileAppConfig(
        app_key="customer_app",
        maintenance_mode=False,
        maintenance_message="Under scheduled maintenance",
        maintenance_affected_versions=[],
        update_needed=False,
        update_affected_versions=[],
        created_at=now,
        updated_at=now,
    )
    db_session.add(cfg)
    await db_session.flush()

    resp = await client.get("/api/v1/config/mobile/customer_app")
    assert resp.status_code == 200
    data = resp.json()
    assert data["app_key"] == "customer_app"
    assert data["maintenance_mode"] is False


@pytest.mark.asyncio
async def test_admin_settings_save_and_get_all_sections(admin_client):
    client, _ = admin_client

    payload = {
        "appSettings": {"aboutAppZemenService": "<p>About Zemen</p>"},
        "generalSettings": {"platformName": "Zemen Service"},
        "policySettings": {
            "privacyPolicy": "<p>Privacy</p>",
            "termsAndConditions": "<p>Terms</p>",
        },
        "paymentSettings": {
            "chapa": {"enable": True, "isActive": True, "publicKey": "CHAPUBK_123"}
        },
        "contactUs": {"email": "support@zemenservice.com", "phoneNumber": "+251941024355"},
        "adminCommission": {"isFix": False, "value": "10", "active": True},
        "commissionTiers": {"currency": "ETB", "bands": [{"fee": 500, "maxGross": 10000}]},
        "statusOptions": [{"flag": "pending", "name": "Pending"}],
        "constants": {"minimum_amount_withdraw": "15"},
    }

    post_resp = await client.post("/api/v1/admin/settings", json=payload)
    assert post_resp.status_code == 200
    saved_ids = {row["id"] for row in post_resp.json()["data"]["app_rows"]}
    assert saved_ids == {
        "settings",
        "general",
        "policy",
        "payment",
        "contact_us",
        "admin_commission",
        "commission_tiers",
        "status",
        "constant",
    }

    get_resp = await client.get("/api/v1/admin/settings")
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["appSettings"] == payload["appSettings"]
    assert body["generalSettings"] == payload["generalSettings"]
    assert body["policySettings"] == payload["policySettings"]
    assert body["paymentSettings"] == payload["paymentSettings"]
    assert body["contactUs"] == payload["contactUs"]
    assert body["adminCommission"] == payload["adminCommission"]
    assert body["commissionTiers"] == payload["commissionTiers"]
    assert body["statusOptions"] == payload["statusOptions"]
    assert body["constants"] == payload["constants"]
    assert "languageSettings" in body
    assert "languages" in body


@pytest.mark.asyncio
async def test_admin_settings_patch_single_by_id_and_alias(admin_client):
    client, _ = admin_client

    # Alias normalization (paymentSettings -> payment) and secret redaction
    patch_resp = await client.patch(
        "/api/v1/admin/settings/paymentSettings",
        json={
            "data": {
                "chapa": {
                    "enable": True,
                    "publicKey": "CHAPUBK_SINGLE",
                    "secretKey": "CHASECK_SINGLE_SECRET",
                }
            }
        },
    )
    assert patch_resp.status_code == 200
    body = patch_resp.json()["data"]
    assert body["id"] == "payment"
    assert body["data"]["chapa"]["publicKey"] == "CHAPUBK_SINGLE"
    assert "secretKey" not in body["data"]["chapa"]
    assert body["updatedAt"] is not None

    # Verify persisted value is returned on filtered GET
    get_resp = await client.get("/api/v1/admin/settings?id=payment")
    assert get_resp.status_code == 200
    assert get_resp.json()["paymentSettings"]["chapa"]["publicKey"] == "CHAPUBK_SINGLE"

    # List section (statusOptions -> status)
    status_resp = await client.patch(
        "/api/v1/admin/settings/statusOptions",
        json={"data": [{"flag": "completed", "name": "Completed"}]},
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["data"]["id"] == "status"
    assert status_resp.json()["data"]["data"] == [{"flag": "completed", "name": "Completed"}]


@pytest.mark.asyncio
async def test_admin_settings_patch_single_validation_and_errors(admin_client):
    client, _ = admin_client

    unknown_resp = await client.patch(
        "/api/v1/admin/settings/unknown_section",
        json={"data": {"foo": "bar"}},
    )
    assert unknown_resp.status_code == 404

    for lang_id in ("languages", "languageSettings"):
        lang_resp = await client.patch(
            f"/api/v1/admin/settings/{lang_id}",
            json={"data": {"en": "English"}},
        )
        assert lang_resp.status_code == 400

    wrong_list_resp = await client.patch(
        "/api/v1/admin/settings/payment",
        json={"data": [{"bad": "shape"}]},
    )
    assert wrong_list_resp.status_code == 422

    wrong_dict_resp = await client.patch(
        "/api/v1/admin/settings/status",
        json={"data": {"bad": "shape"}},
    )
    assert wrong_dict_resp.status_code == 422

