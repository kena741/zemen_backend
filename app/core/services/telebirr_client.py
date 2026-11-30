"""Telebirr H5 / SuperApp C2B client — ported from zemen-web lib/telebirr.ts.

Env secrets preferred; optional overlay from app_settings.payment.telebirr.
"""

from __future__ import annotations

import base64
import logging
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.config import settings

logger = logging.getLogger(__name__)

EXCLUDED_SIGN_FIELDS = frozenset(
    {
        "sign",
        "sign_type",
        "header",
        "refund_info",
        "openType",
        "raw_request",
        "biz_content",
    }
)

SUCCESS_STATUSES = frozenset({"PAY_SUCCESS", "SUCCESS", "PAID", "COMPLETED"})
FAILED_STATUSES = frozenset(
    {"PAY_FAILED", "FAILED", "PAY_CANCEL", "CANCEL", "CANCELLED"}
)

TelebirrCheckoutMode = Literal["h5", "miniapp"]


@dataclass(frozen=True)
class ResolvedTelebirrConfig:
    fabric_app_id: str
    app_secret: str
    merchant_app_id: str
    merchant_code: str
    private_key: str
    base_url: str
    web_base_url: str
    notify_url: str
    verify_ssl: bool


@dataclass(frozen=True)
class TelebirrCheckoutResult:
    checkout_url: str
    raw_request: str
    merch_order_id: str
    prepay_id: str
    merchant_app_id: str
    merch_code: str
    amount: str


@dataclass(frozen=True)
class TelebirrOrderStatus:
    paid: bool
    failed: bool
    trade_status: str
    amount: str
    payment_order_id: str | None
    merch_order_id: str
    trans_id: str


class TelebirrError(Exception):
    """Raised when Telebirr gateway calls fail."""


def normalize_private_key(key: str) -> str:
    """Ethio Telecom often issues bare base64 DER — normalize to PEM."""
    trimmed = (key or "").strip()
    if not trimmed:
        return trimmed
    if "-----BEGIN" in trimmed:
        return trimmed.replace("\\n", "\n")
    body = re.sub(r"\s+", "", trimmed.replace("\\n", ""))
    wrapped = "\n".join(body[i : i + 64] for i in range(0, len(body), 64))
    candidates = [
        f"-----BEGIN {label}-----\n{wrapped}\n-----END {label}-----\n"
        for label in ("PRIVATE KEY", "RSA PRIVATE KEY")
    ]
    for pem in candidates:
        try:
            serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
            return pem
        except Exception:
            continue
    return candidates[0]


def resolve_environment_urls(environment: str | None = None) -> tuple[str, str]:
    """Resolve Telebirr API + paygate URLs from Settings (.env), not hardcoded hosts."""
    env_name = (
        (environment or settings.TELEBIRR_ENVIRONMENT or "production").strip().lower()
    )
    if env_name in {"production", "prod", "live"}:
        base = (settings.TELEBIRR_BASE_URL_PRODUCTION or "").strip()
        web = (settings.TELEBIRR_WEB_BASE_URL_PRODUCTION or "").strip()
    else:
        base = (settings.TELEBIRR_BASE_URL_TEST or "").strip()
        web = (settings.TELEBIRR_WEB_BASE_URL_TEST or "").strip()
    return base.rstrip("/"), web


def resolve_telebirr_settings(settings_data: Any) -> dict[str, Any]:
    """Extract telebirr block from app_settings.payment data."""
    if not isinstance(settings_data, dict):
        return {}
    maybe = settings_data.get("telebirr")
    if not isinstance(maybe, dict):
        return {}
    return maybe


def load_telebirr_config(
    settings_data: Any | None = None,
) -> ResolvedTelebirrConfig | None:
    from_db = resolve_telebirr_settings(settings_data)

    environment = (
        (settings.TELEBIRR_ENVIRONMENT or "").strip()
        or str(from_db.get("environment") or "").strip()
        or "production"
    )
    default_base, default_web = resolve_environment_urls(environment)
    # Explicit TELEBIRR_BASE_URL / WEB_BASE_URL (post Settings resolve) win; then DB; then env defaults
    base_url = (
        (settings.TELEBIRR_BASE_URL or "").strip()
        or str(from_db.get("baseUrl") or "").strip()
        or default_base
    ).rstrip("/")
    web_base_url = (
        (settings.TELEBIRR_WEB_BASE_URL or "").strip()
        or str(from_db.get("webBaseUrl") or "").strip()
        or default_web
    )

    fabric_app_id = (
        (settings.TELEBIRR_FABRIC_APP_ID or "").strip()
        or str(from_db.get("fabricAppId") or "").strip()
    )
    app_secret = (
        (settings.TELEBIRR_APP_SECRET or "").strip()
        or str(from_db.get("appSecret") or "").strip()
    )
    merchant_app_id = (
        (settings.TELEBIRR_MERCHANT_APP_ID or "").strip()
        or str(from_db.get("merchantAppId") or "").strip()
    )
    merchant_code = (
        (settings.TELEBIRR_MERCHANT_CODE or "").strip()
        or str(from_db.get("merchantCode") or "").strip()
    )
    private_key_raw = (
        (settings.TELEBIRR_PRIVATE_KEY or "").strip()
        or str(from_db.get("privateKey") or "").strip()
    )

    api_public = (settings.API_PUBLIC_URL or "").strip().rstrip("/")
    notify_url = (settings.TELEBIRR_NOTIFY_URL or "").strip()
    if not notify_url and api_public:
        notify_url = f"{api_public}/api/v1/payments/telebirr/notify"

    if not all(
        [fabric_app_id, app_secret, merchant_app_id, merchant_code, private_key_raw]
    ):
        return None
    if not notify_url:
        logger.warning("Telebirr configured but TELEBIRR_NOTIFY_URL / API_PUBLIC_URL missing")
        return None

    return ResolvedTelebirrConfig(
        fabric_app_id=fabric_app_id,
        app_secret=app_secret,
        merchant_app_id=merchant_app_id,
        merchant_code=merchant_code,
        private_key=normalize_private_key(private_key_raw),
        base_url=base_url,
        web_base_url=web_base_url,
        notify_url=notify_url,
        verify_ssl=bool(settings.TELEBIRR_VERIFY_SSL),
    )


def generate_merch_order_id(prefix: str = "api") -> str:
    """Telebirr merch_order_id must be alphanumeric only."""
    rand = secrets.token_hex(4)
    raw = f"{prefix}{int(time.time() * 1000)}{rand}"
    return re.sub(r"[^A-Za-z0-9]", "", raw)[:64]


def sanitize_merch_order_id(raw: str) -> str:
    """Strip Telebirr return-URL junk (second ?trans_end_time=...)."""
    base = (raw or "").strip().split("?")[0].split("&")[0].split("#")[0]
    return re.sub(r"[^A-Za-z0-9]", "", base)[:64]


def _create_time_stamp() -> str:
    return str(int(time.time()))


def _create_nonce_str() -> str:
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return "".join(secrets.choice(alphabet) for _ in range(32))


def build_canonical_string(fields: dict[str, Any]) -> str:
    field_map: dict[str, Any] = {}
    for key, value in fields.items():
        if key in EXCLUDED_SIGN_FIELDS:
            continue
        field_map[key] = value
    biz = fields.get("biz_content")
    if isinstance(biz, dict):
        for key, value in biz.items():
            if key in EXCLUDED_SIGN_FIELDS:
                continue
            field_map[key] = value
    sorted_keys = sorted(field_map.keys())
    return "&".join(f"{key}={field_map[key]}" for key in sorted_keys)


def sign_request_object(private_key_pem: str, request_object: dict[str, Any]) -> str:
    canonical = build_canonical_string(request_object)
    key = serialization.load_pem_private_key(
        private_key_pem.encode("utf-8"), password=None
    )
    if not isinstance(key, rsa.RSAPrivateKey):
        raise TelebirrError("Telebirr private key must be RSA")
    signature = key.sign(
        canonical.encode("utf-8"),
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=32,
        ),
        hashes.SHA256(),
    )
    return base64.b64encode(signature).decode("ascii")


def _sanitize_title(title: str) -> str:
    cleaned = re.sub(r"[^\w\s\-.,&()]", "", title or "", flags=re.UNICODE).strip()
    return (cleaned[:128] if cleaned else "Zemen payment")


def format_amount(amount: str | float | int) -> str:
    if isinstance(amount, (int, float)):
        n = float(amount)
    else:
        n = float(str(amount).strip())
    if not (n > 0):
        raise TelebirrError("Invalid payment amount")
    return f"{n:.2f}"


def is_success_status(status: str) -> bool:
    return (status or "").strip().upper() in SUCCESS_STATUSES


async def _post_json(
    url: str,
    headers: dict[str, str],
    body: Any,
    *,
    verify_ssl: bool,
) -> tuple[int, dict[str, Any]]:
    async with httpx.AsyncClient(timeout=30.0, verify=verify_ssl) as client:
        response = await client.post(url, headers=headers, json=body)
        try:
            json_body = response.json()
        except Exception:
            json_body = {"raw": response.text}
        if not isinstance(json_body, dict):
            json_body = {"raw": json_body}
        return response.status_code, json_body


async def apply_fabric_token(config: ResolvedTelebirrConfig) -> str:
    status, json_body = await _post_json(
        f"{config.base_url}/payment/v1/token",
        {
            "Content-Type": "application/json",
            "X-APP-Key": config.fabric_app_id,
        },
        {"appSecret": config.app_secret},
        verify_ssl=config.verify_ssl,
    )
    token = str(json_body.get("token") or "").strip()
    if status < 200 or status >= 300 or not token:
        detail = (
            json_body.get("errorMsg")
            or json_body.get("message")
            or json_body.get("error")
            or json_body.get("errorCode")
            or status
        )
        raise TelebirrError(f"Telebirr token failed: {detail}")
    return token if token.startswith("Bearer ") else f"Bearer {token}"


async def send_signed_request(
    config: ResolvedTelebirrConfig,
    path: str,
    req_object: dict[str, Any],
    fabric_token: str,
) -> dict[str, Any]:
    status, json_body = await _post_json(
        f"{config.base_url}{path}",
        {
            "Content-Type": "application/json",
            "X-APP-Key": config.fabric_app_id,
            "Authorization": fabric_token,
        },
        req_object,
        verify_ssl=config.verify_ssl,
    )
    if status < 200 or status >= 300:
        raise TelebirrError(
            f"Telebirr request failed ({status}): {json_body}"
        )
    code = "" if json_body.get("code") is None else str(json_body.get("code"))
    if code and code not in {"00000", "0"}:
        raise TelebirrError(
            f"Telebirr API error {code}: "
            f"{json_body.get('msg') or json_body.get('message') or json_body}"
        )
    return json_body


def build_checkout_payload(
    config: ResolvedTelebirrConfig,
    prepay_id: str,
    trade_type: Literal["Checkout", "InApp"],
) -> tuple[str, str]:
    """Return (raw_request, checkout_url)."""
    payload_map = {
        "appid": config.merchant_app_id,
        "merch_code": config.merchant_code,
        "nonce_str": _create_nonce_str(),
        "prepay_id": prepay_id,
        "timestamp": _create_time_stamp(),
    }
    sign = sign_request_object(config.private_key, payload_map)
    base_parts = [
        f"appid={payload_map['appid']}",
        f"merch_code={payload_map['merch_code']}",
        f"nonce_str={payload_map['nonce_str']}",
        f"prepay_id={payload_map['prepay_id']}",
        f"timestamp={payload_map['timestamp']}",
    ]
    raw_request = "&".join([*base_parts, f"sign={sign}", "sign_type=SHA256WithRSA"])
    checkout_query = "&".join(
        [
            *base_parts,
            f"sign={quote(sign, safe='')}",
            "sign_type=SHA256WithRSA",
            "version=1.0",
            f"trade_type={trade_type}",
        ]
    )
    return raw_request, f"{config.web_base_url}{checkout_query}"


async def create_checkout(
    *,
    config: ResolvedTelebirrConfig,
    title: str,
    amount: str | float | int,
    redirect_url: str,
    merch_order_id: str | None = None,
    mode: TelebirrCheckoutMode = "h5",
) -> TelebirrCheckoutResult:
    checkout_mode: TelebirrCheckoutMode = "miniapp" if mode == "miniapp" else "h5"
    trade_type: Literal["Checkout", "InApp"] = (
        "InApp" if checkout_mode == "miniapp" else "Checkout"
    )
    # Same merchant payee type as H5; docs sample 3000 for InApp is rejected (60320019).
    payee_type = "5000"

    order_id = sanitize_merch_order_id(merch_order_id or "") or generate_merch_order_id()
    amount_str = format_amount(amount)
    title_clean = _sanitize_title(title)
    fabric_token = await apply_fabric_token(config)

    req: dict[str, Any] = {
        "timestamp": _create_time_stamp(),
        "nonce_str": _create_nonce_str(),
        "method": "payment.preorder",
        "version": "1.0",
        "biz_content": {
            "notify_url": config.notify_url,
            "appid": config.merchant_app_id,
            "merch_code": config.merchant_code,
            "merch_order_id": order_id,
            "trade_type": trade_type,
            "title": title_clean,
            "total_amount": amount_str,
            "trans_currency": "ETB",
            "timeout_express": "120m",
            "redirect_url": redirect_url,
            "business_type": "BuyGoods",
            "payee_identifier": config.merchant_code,
            "payee_identifier_type": "04",
            "payee_type": payee_type,
        },
    }
    req["sign"] = sign_request_object(config.private_key, req)
    req["sign_type"] = "SHA256WithRSA"

    result = await send_signed_request(
        config, "/payment/v1/merchant/preOrder", req, fabric_token
    )
    biz = result.get("biz_content") if isinstance(result.get("biz_content"), dict) else {}
    prepay_id = str(biz.get("prepay_id") or "").strip()
    if not prepay_id:
        raise TelebirrError(f"Telebirr preOrder missing prepay_id: {result}")

    raw_request, checkout_url = build_checkout_payload(config, prepay_id, trade_type)
    return TelebirrCheckoutResult(
        checkout_url=checkout_url,
        raw_request=raw_request,
        merch_order_id=order_id,
        prepay_id=prepay_id,
        merchant_app_id=config.merchant_app_id,
        merch_code=config.merchant_code,
        amount=amount_str,
    )


async def query_order_status(
    *,
    config: ResolvedTelebirrConfig,
    merch_order_id: str,
) -> TelebirrOrderStatus:
    order_id = sanitize_merch_order_id(merch_order_id)
    if not order_id:
        raise TelebirrError("merch_order_id is required")

    fabric_token = await apply_fabric_token(config)
    req: dict[str, Any] = {
        "timestamp": _create_time_stamp(),
        "nonce_str": _create_nonce_str(),
        "method": "payment.queryorder",
        "version": "1.0",
        "biz_content": {
            "appid": config.merchant_app_id,
            "merch_code": config.merchant_code,
            "merch_order_id": order_id,
        },
    }
    req["sign"] = sign_request_object(config.private_key, req)
    req["sign_type"] = "SHA256WithRSA"

    result = await send_signed_request(
        config, "/payment/v1/merchant/queryOrder", req, fabric_token
    )
    biz = result.get("biz_content") if isinstance(result.get("biz_content"), dict) else {}

    def pick(*keys: str) -> str:
        for key in keys:
            value = biz.get(key)
            if value is not None and str(value) != "":
                return str(value)
        return ""

    trade_status = pick("trade_status", "tradeStatus", "order_status", "orderStatus")
    payment_order_id = pick("payment_order_id", "paymentOrderId")
    resolved_order = (
        sanitize_merch_order_id(pick("merch_order_id", "merchOrderId") or order_id)
        or order_id
    )

    return TelebirrOrderStatus(
        paid=bool(trade_status) and is_success_status(trade_status),
        failed=bool(trade_status)
        and trade_status.strip().upper() in FAILED_STATUSES,
        trade_status=trade_status,
        amount=pick("total_amount", "totalAmount"),
        payment_order_id=payment_order_id or None,
        merch_order_id=resolved_order,
        trans_id=pick("trans_id", "transId"),
    )


def unwrap_notify(payload: dict[str, Any]) -> dict[str, Any]:
    inner = payload.get("data")
    if (
        isinstance(inner, dict)
        and "merch_order_id" in inner
    ):
        return inner
    return payload


def is_notify_success(notification: dict[str, Any]) -> bool:
    trade_status = str(notification.get("trade_status") or notification.get("status") or "")
    return bool(trade_status) and is_success_status(trade_status)
