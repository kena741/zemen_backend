"""Telebirr checkout + verify orchestration (parity with zemen-web telebirrServer)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import payment_writes
from app.core.services.chapa_payment_service import ChapaPaymentService
from app.core.services.telebirr_client import (
    TelebirrCheckoutMode,
    TelebirrError,
    create_checkout,
    is_notify_success,
    load_telebirr_config,
    query_order_status,
    sanitize_merch_order_id,
    unwrap_notify,
)
from app.domain.exceptions import EntityNotFoundError, ValidationError
from app.persistence.repositories.app_settings_repo import AppSettingsRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.service_repo import ServiceRepository

logger = logging.getLogger(__name__)

MIN_AMOUNT = 1.0
MAX_AMOUNT = 500_000.0

TelebirrPurpose = Literal["wallet", "activation", "booking", "tier", "featured"]


class TelebirrPaymentService:
    def __init__(
        self,
        db: AsyncSession,
        app_settings_repo: AppSettingsRepository,
        provider_repo: ProviderRepository,
        service_repo: ServiceRepository,
        chapa_payment_service: ChapaPaymentService,
    ) -> None:
        self.db = db
        self.app_settings_repo = app_settings_repo
        self.provider_repo = provider_repo
        self.service_repo = service_repo
        self.chapa = chapa_payment_service

    async def _config(self):
        setting = await self.app_settings_repo.get_by_id("payment")
        data = setting.data if setting else None
        config = load_telebirr_config(data)
        if config is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Telebirr is not configured",
            )
        return config

    async def initialize_checkout(
        self,
        *,
        ctx: AuthContext,
        amount: float,
        purpose: str = "wallet",
        return_url: str | None = None,
        return_path: str | None = None,
        mode: TelebirrCheckoutMode = "h5",
        provider_id: UUID | None = None,
        booking_id: UUID | None = None,
        service_id: UUID | None = None,
        web_base_url: str | None = None,
    ) -> dict[str, Any]:
        if amount < MIN_AMOUNT or amount > MAX_AMOUNT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Amount must be between ETB {int(MIN_AMOUNT)} "
                    f"and {int(MAX_AMOUNT):,}"
                ),
            )

        purpose_clean = (purpose or "wallet").strip().lower()
        if purpose_clean not in {"wallet", "activation", "booking", "tier", "featured"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unknown payment purpose",
            )

        checkout_mode: TelebirrCheckoutMode = "miniapp" if mode == "miniapp" else "h5"
        config = await self._config()

        # Build redirect URL: prefer absolute return_url, else web_base + return_path
        if return_url and return_url.strip().startswith("http"):
            redirect = return_url.strip()
        else:
            base = (web_base_url or "").strip().rstrip("/")
            path = (return_path or "/pay/done").strip() or "/pay/done"
            if not path.startswith("/"):
                path = f"/{path}"
            if not base:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="returnUrl or webBaseUrl+returnPath is required",
                )
            redirect = f"{base}{path}"

        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        parts = urlsplit(redirect)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        # tx_ref filled after we know merch order id — create_checkout generates it
        # We generate merch id first so redirect can include it.
        from app.core.services.telebirr_client import generate_merch_order_id

        tx_ref = generate_merch_order_id("api")
        query["tx_ref"] = tx_ref
        query["purpose"] = purpose_clean
        query["amount"] = f"{amount:.2f}"
        redirect = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )

        if purpose_clean == "activation":
            pid = provider_id or ctx.provider_id
            if pid is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Provider profile required",
                )
            if ctx.provider_id is not None and pid != ctx.provider_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
            await self.provider_repo.update_provider(
                provider_id=pid,
                values={"activation_tx_ref": tx_ref},
            )

        try:
            checkout = await create_checkout(
                config=config,
                title=f"Zemen {purpose_clean} ETB {amount:.2f}",
                amount=amount,
                merch_order_id=tx_ref,
                redirect_url=redirect,
                mode=checkout_mode,
            )
        except TelebirrError as exc:
            logger.exception("Telebirr create order failed")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

        return {
            "status": "success",
            "checkoutUrl": checkout.checkout_url,
            "rawRequest": checkout.raw_request,
            "txRef": checkout.merch_order_id,
            "prepayId": checkout.prepay_id,
            "merchantAppId": checkout.merchant_app_id,
            "merchCode": checkout.merch_code,
            "amount": checkout.amount,
            "mode": checkout_mode,
        }

    async def handle_notify(self, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
        notification = unwrap_notify(payload)
        merch_order_id = sanitize_merch_order_id(
            str(notification.get("merch_order_id") or "")
        )
        if not merch_order_id:
            return {"success": False, "message": "merch_order_id missing"}, 400

        config = await self._config()
        try:
            order = await query_order_status(config=config, merch_order_id=merch_order_id)
        except TelebirrError as exc:
            logger.exception("Telebirr notify queryOrder failed")
            return {"success": False, "message": str(exc)}, 500

        notify_looks_paid = is_notify_success(notification)
        if not order.paid and not notify_looks_paid:
            return {
                "success": True,
                "message": (
                    f"Acknowledged non-success status "
                    f"{order.trade_status or 'unknown'}"
                ),
            }, 200

        if not order.paid:
            return {
                "success": False,
                "message": f"Order not paid yet ({order.trade_status or 'unknown'})",
            }, 202

        return {
            "success": True,
            "message": "Payment confirmed",
            "merch_order_id": merch_order_id,
        }, 200

    async def _require_paid(
        self,
        *,
        tx_ref: str,
        fallback_amount: float | None,
    ) -> tuple[str, Decimal]:
        config = await self._config()
        order_id = sanitize_merch_order_id(tx_ref)
        if not order_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tx_ref is required",
            )
        try:
            order = await query_order_status(config=config, merch_order_id=order_id)
        except TelebirrError as exc:
            message = str(exc)
            pending = "unavailable" in message.lower() or "timeout" in message.lower()
            raise HTTPException(
                status_code=status.HTTP_202_ACCEPTED if pending else status.HTTP_402_PAYMENT_REQUIRED,
                detail={
                    "status": "pending" if pending else "failed",
                    "error": message,
                    "tx_ref": order_id,
                },
            ) from exc

        if order.paid:
            if order.amount and Decimal(str(order.amount)) > 0:
                amt = Decimal(str(order.amount)).quantize(Decimal("0.01"))
            else:
                amt = Decimal(str(fallback_amount or 0)).quantize(Decimal("0.01"))
            return order_id, amt

        if order.failed:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail={
                    "status": "failed",
                    "error": f"Telebirr status is {order.trade_status or 'failed'}",
                    "tx_ref": order_id,
                },
            )

        raise HTTPException(
            status_code=status.HTTP_202_ACCEPTED,
            detail={
                "status": "pending",
                "error": f"Telebirr status is {order.trade_status or 'pending'}",
                "tx_ref": order_id,
            },
        )

    async def verify(
        self,
        *,
        ctx: AuthContext,
        tx_ref: str,
        purpose: str = "wallet",
        amount: float | None = None,
        account_type: str = "customer",
        provider_id: UUID | None = None,
        booking_id: UUID | None = None,
        service_id: UUID | None = None,
        tier_max: int | None = None,
        remaining_balance: bool = False,
        extra_payment: bool = False,
    ) -> dict[str, Any]:
        purpose_clean = (purpose or "wallet").strip().lower()
        order_id, paid_amount = await self._require_paid(
            tx_ref=tx_ref, fallback_amount=amount
        )

        if purpose_clean == "wallet":
            result = await payment_writes.credit_wallet_topup(
                self.db,
                ctx=ctx,
                tx_ref=order_id,
                amount=paid_amount,
                account_type=account_type or "customer",
                payment_type="telebirr",
            )
            return {**result, "gateway": "telebirr"}

        if purpose_clean == "activation":
            pid = provider_id or ctx.provider_id
            if pid is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Provider not found",
                )
            if ctx.provider_id is not None and pid != ctx.provider_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
            return await self._apply_activation(pid, order_id)

        if purpose_clean == "tier":
            pid = provider_id or ctx.provider_id
            if pid is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Provider not found",
                )
            if ctx.provider_id is not None and pid != ctx.provider_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
            return await self.chapa.verify_service_tier_payment(
                tx_ref=order_id,
                provider_id=pid,
                amount=float(paid_amount),
                target_tier=tier_max,
                skip_gateway_verify=True,
            )

        if purpose_clean == "featured":
            pid = provider_id or ctx.provider_id
            if pid is None or service_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="providerId and serviceId are required",
                )
            if ctx.provider_id is not None and pid != ctx.provider_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
            return await self._apply_featured(pid, service_id, order_id)

        if purpose_clean == "booking":
            if booking_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="bookingId is required",
                )
            return await payment_writes.finalize_booking_telebirr_payment(
                self.db,
                ctx=ctx,
                booking_id=booking_id,
                tx_ref=order_id,
                amount=paid_amount,
                remaining_balance=remaining_balance,
                extra_payment=extra_payment,
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown payment purpose",
        )

    async def _apply_activation(self, provider_id: UUID, tx_ref: str) -> dict[str, Any]:
        provider = await self.provider_repo.get_by_id(provider_id)
        if not provider:
            raise EntityNotFoundError("Provider", provider_id)
        if provider.activation_paid:
            return {
                "status": "already_activated",
                "message": "Provider account has already paid activation.",
                "provider_id": str(provider_id),
                "gateway": "telebirr",
            }
        now = datetime.now(timezone.utc)
        await self.provider_repo.update_provider(
            provider_id=provider_id,
            values={
                "activation_paid": True,
                "activation_paid_at": now,
                "activation_tx_ref": tx_ref.strip(),
                "service_tier_max": max(1, getattr(provider, "service_tier_max", 1) or 1),
            },
        )
        return {
            "status": "success",
            "message": "Provider activation verified successfully.",
            "provider_id": str(provider_id),
            "activation_paid": True,
            "gateway": "telebirr",
            "tx_ref": tx_ref,
        }

    async def _apply_featured(
        self, provider_id: UUID, service_id: UUID, tx_ref: str
    ) -> dict[str, Any]:
        service = await self.service_repo.get_by_id(service_id)
        if not service:
            raise EntityNotFoundError("Service", service_id)
        if service.provider_id != provider_id:
            raise ValidationError("You do not own this service.")
        now = datetime.now(timezone.utc)
        # Match web edge fallback: request featured (pending) after pay.
        # Prefer approved when backend owns fulfillment (same as Chapa path).
        await self.service_repo.update_service_fields(
            service_id=service_id,
            provider_id=provider_id,
            patch={
                "feature": True,
                "feature_requested_status": "approved",
                "feature_requested_at": now,
            },
            is_admin_or_system=True,
        )
        return {
            "status": "success",
            "message": "Service successfully marked as featured.",
            "service_id": str(service_id),
            "feature": True,
            "gateway": "telebirr",
            "tx_ref": tx_ref,
        }
