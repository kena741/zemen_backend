"""Unit tests for Telebirr client helpers (no live gateway)."""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.core.services import telebirr_client as tb


def _rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem.decode("utf-8")


def test_sanitize_merch_order_id_strips_junk():
    raw = "web123abc?trans_end_time=2024#frag"
    assert tb.sanitize_merch_order_id(raw) == "web123abc"


def test_generate_merch_order_id_alphanumeric():
    mid = tb.generate_merch_order_id("api")
    assert mid.isalnum()
    assert len(mid) <= 64
    assert mid.startswith("api")


def test_normalize_private_key_pem_passthrough():
    pem = _rsa_pem()
    assert "BEGIN" in tb.normalize_private_key(pem)


def test_normalize_private_key_bare_base64():
    pem = _rsa_pem()
    # Strip headers to bare base64 body
    body = "".join(
        line
        for line in pem.splitlines()
        if line and not line.startswith("-----")
    )
    normalized = tb.normalize_private_key(body)
    assert "BEGIN" in normalized
    serialization.load_pem_private_key(normalized.encode(), password=None)


def test_build_canonical_string_sorts_and_flattens_biz():
    fields = {
        "timestamp": "1",
        "nonce_str": "n",
        "sign": "ignored",
        "biz_content": {"appid": "a", "merch_code": "m"},
    }
    canonical = tb.build_canonical_string(fields)
    assert canonical == "appid=a&merch_code=m&nonce_str=n&timestamp=1"


def test_sign_request_object_verifiable():
    pem = _rsa_pem()
    req = {
        "timestamp": "1700000000",
        "nonce_str": "ABC",
        "biz_content": {"appid": "app", "merch_code": "code"},
    }
    sig_b64 = tb.sign_request_object(pem, req)
    sig = base64.b64decode(sig_b64)
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    public = key.public_key()
    public.verify(
        sig,
        tb.build_canonical_string(req).encode("utf-8"),
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32),
        hashes.SHA256(),
    )


def test_unwrap_notify_and_success():
    wrapped = {"data": {"merch_order_id": "x1", "trade_status": "PAY_SUCCESS"}}
    inner = tb.unwrap_notify(wrapped)
    assert inner["merch_order_id"] == "x1"
    assert tb.is_notify_success(inner) is True
    assert tb.is_notify_success({"trade_status": "PAY_FAILED"}) is False


def test_format_amount():
    assert tb.format_amount(12) == "12.00"
    assert tb.format_amount("3.5") == "3.50"


def test_resolve_environment_urls(monkeypatch):
    monkeypatch.setattr(
        tb.settings,
        "TELEBIRR_BASE_URL_PRODUCTION",
        "https://prod.example/gateway",
    )
    monkeypatch.setattr(
        tb.settings,
        "TELEBIRR_WEB_BASE_URL_PRODUCTION",
        "https://prod.example/paygate?",
    )
    monkeypatch.setattr(
        tb.settings,
        "TELEBIRR_BASE_URL_TEST",
        "https://test.example/gateway",
    )
    monkeypatch.setattr(
        tb.settings,
        "TELEBIRR_WEB_BASE_URL_TEST",
        "https://test.example/paygate?",
    )
    prod_base, prod_web = tb.resolve_environment_urls("production")
    assert prod_base == "https://prod.example/gateway"
    assert prod_web.startswith("https://prod.example/paygate")
    test_base, _ = tb.resolve_environment_urls("test")
    assert test_base == "https://test.example/gateway"


def test_load_telebirr_config_requires_fields(monkeypatch):
    monkeypatch.setattr(tb.settings, "TELEBIRR_FABRIC_APP_ID", "")
    monkeypatch.setattr(tb.settings, "TELEBIRR_APP_SECRET", "")
    monkeypatch.setattr(tb.settings, "TELEBIRR_MERCHANT_APP_ID", "")
    monkeypatch.setattr(tb.settings, "TELEBIRR_MERCHANT_CODE", "")
    monkeypatch.setattr(tb.settings, "TELEBIRR_PRIVATE_KEY", "")
    monkeypatch.setattr(tb.settings, "API_PUBLIC_URL", "")
    assert tb.load_telebirr_config() is None


def test_load_telebirr_config_from_env(monkeypatch):
    pem = _rsa_pem()
    monkeypatch.setattr(tb.settings, "TELEBIRR_FABRIC_APP_ID", "fab")
    monkeypatch.setattr(tb.settings, "TELEBIRR_APP_SECRET", "sec")
    monkeypatch.setattr(tb.settings, "TELEBIRR_MERCHANT_APP_ID", "mapp")
    monkeypatch.setattr(tb.settings, "TELEBIRR_MERCHANT_CODE", "mcode")
    monkeypatch.setattr(tb.settings, "TELEBIRR_PRIVATE_KEY", pem)
    monkeypatch.setattr(tb.settings, "API_PUBLIC_URL", "https://api.example.com")
    monkeypatch.setattr(tb.settings, "TELEBIRR_NOTIFY_URL", "")
    monkeypatch.setattr(tb.settings, "TELEBIRR_ENVIRONMENT", "test")
    monkeypatch.setattr(tb.settings, "TELEBIRR_BASE_URL", "")
    monkeypatch.setattr(tb.settings, "TELEBIRR_WEB_BASE_URL", "")
    monkeypatch.setattr(
        tb.settings,
        "TELEBIRR_BASE_URL_TEST",
        "https://test.example/gateway",
    )
    monkeypatch.setattr(
        tb.settings,
        "TELEBIRR_WEB_BASE_URL_TEST",
        "https://test.example/paygate?",
    )
    monkeypatch.setattr(tb.settings, "TELEBIRR_VERIFY_SSL", False)
    cfg = tb.load_telebirr_config()
    assert cfg is not None
    assert cfg.fabric_app_id == "fab"
    assert cfg.notify_url.endswith("/api/v1/payments/telebirr/notify")
    assert cfg.base_url == "https://test.example/gateway"
