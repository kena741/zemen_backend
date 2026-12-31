"""Pluggable SMS Provider interface and implementations."""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

import httpx

from app.config import settings
from app.core.sms.otp_engine import OtpEngine

logger = logging.getLogger("sms")


@runtime_checkable
class SMSProvider(Protocol):
    """Protocol defining the SMS provider contract."""

    async def send_otp(self, recipient: str, code: str, message_prefix: str = "Your verification code is") -> bool:
        """Send a one-time password to the specified recipient."""
        ...

    async def send_sms(self, recipient: str, message: str) -> bool:
        """Send a plain text SMS message to the specified recipient."""
        ...

    async def send_challenge(
        self,
        recipient: str,
        code_length: int = 6,
        ttl_seconds: int = 300,
        message_prefix: str = "Your verification code is",
    ) -> dict[str, Any] | None:
        """Generate and dispatch an OTP challenge, returning provider response with verificationId."""
        ...

    async def verify_challenge(
        self,
        code: str,
        recipient: str | None = None,
        verification_id: str | None = None,
    ) -> bool:
        """Verify an OTP challenge code against the provider."""
        ...


class MockSMSProvider:
    """Mock SMS provider that logs messages and stores dispatched items in memory for testing."""

    def __init__(self) -> None:
        self.dispatched_messages: list[dict[str, str]] = []
        self.dispatched_otps: list[dict[str, str]] = []
        self._otp_engine = OtpEngine()

    async def send_otp(self, recipient: str, code: str, message_prefix: str = "Your verification code is") -> bool:
        logger.info("[MOCK SMS] OTP to %s: %s %s", recipient, message_prefix, code)
        self.dispatched_otps.append({"recipient": recipient, "code": code, "prefix": message_prefix})
        return True

    async def send_sms(self, recipient: str, message: str) -> bool:
        logger.info("[MOCK SMS] Message to %s: %s", recipient, message)
        self.dispatched_messages.append({"recipient": recipient, "message": message})
        return True

    async def send_challenge(
        self,
        recipient: str,
        code_length: int = 6,
        ttl_seconds: int = 300,
        message_prefix: str = "Your verification code is",
    ) -> dict[str, Any] | None:
        code, verification_id = self._otp_engine.generate_otp(
            phone=recipient, length=code_length, ttl_seconds=ttl_seconds
        )
        await self.send_otp(recipient=recipient, code=code, message_prefix=message_prefix)
        return {
            "acknowledge": "success",
            "response": {"verificationId": verification_id, "code": code},
        }

    async def verify_challenge(
        self,
        code: str,
        recipient: str | None = None,
        verification_id: str | None = None,
    ) -> bool:
        if not recipient:
            return False
        return self._otp_engine.verify_otp(
            phone=recipient, code=code, verification_id=verification_id
        )

    def clear(self) -> None:
        self.dispatched_messages.clear()
        self.dispatched_otps.clear()
        self._otp_engine.clear()


class GenericExternalSMSProvider:
    """Pluggable HTTP gateway adapter for connecting to an external SMS gateway."""

    def __init__(
        self,
        gateway_url: str | None = None,
        api_key: str | None = None,
        sender_id: str = "Zemen",
    ) -> None:
        self.gateway_url = gateway_url or getattr(settings, "SMS_GATEWAY_URL", None)
        self.api_key = api_key or getattr(settings, "SMS_API_KEY", None)
        self.sender_id = sender_id or getattr(settings, "SMS_SENDER_ID", "Zemen")
        self._otp_engine = OtpEngine()

    async def send_otp(self, recipient: str, code: str, message_prefix: str = "Your verification code is") -> bool:
        message = f"{message_prefix} {code}"
        return await self.send_sms(recipient, message)

    async def send_challenge(
        self,
        recipient: str,
        code_length: int = 6,
        ttl_seconds: int = 300,
        message_prefix: str = "Your verification code is",
    ) -> dict[str, Any] | None:
        code, verification_id = self._otp_engine.generate_otp(
            phone=recipient, length=code_length, ttl_seconds=ttl_seconds
        )
        ok = await self.send_otp(recipient=recipient, code=code, message_prefix=message_prefix)
        if not ok:
            return None
        return {"acknowledge": "success", "response": {"verificationId": verification_id}}

    async def verify_challenge(
        self,
        code: str,
        recipient: str | None = None,
        verification_id: str | None = None,
    ) -> bool:
        if not recipient:
            return False
        return self._otp_engine.verify_otp(
            phone=recipient, code=code, verification_id=verification_id
        )

    async def send_sms(self, recipient: str, message: str) -> bool:
        if not self.gateway_url:
            logger.warning("No SMS gateway URL configured. Discarding SMS to %s: %s", recipient, message)
            return False

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "recipient": recipient,
            "message": message,
            "sender": self.sender_id,
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(self.gateway_url, json=payload, headers=headers)
                return res.is_success
        except Exception as exc:
            logger.error("Failed to deliver SMS to %s via external provider: %s", recipient, exc)
            return False


_global_sms_provider: SMSProvider | None = None


def get_sms_provider() -> SMSProvider:
    """Dependency injector / factory for obtaining the active SMS provider."""
    global _global_sms_provider
    if _global_sms_provider is None:
        from app.core.sms.afro_provider import AfroSMSProvider

        provider_type = (getattr(settings, "SMS_PROVIDER", None) or "").lower().strip()
        afro_token = (getattr(settings, "AFRO_SMS_TOKEN", None) or "").strip()

        if (provider_type == "afromessage" and afro_token) or (afro_token and provider_type != "mock"):
            _global_sms_provider = AfroSMSProvider()
        elif getattr(settings, "SMS_GATEWAY_URL", None):
            _global_sms_provider = GenericExternalSMSProvider()
        else:
            _global_sms_provider = MockSMSProvider()
    return _global_sms_provider


def set_sms_provider(provider: SMSProvider) -> None:
    """Override the global SMS provider (useful in tests)."""
    global _global_sms_provider
    _global_sms_provider = provider

