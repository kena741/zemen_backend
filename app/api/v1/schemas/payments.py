"""Pydantic schemas for Payments, Chapa verifications, and Taxes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.api.v1.schemas.base import MobileApiSchema


class ChapaVerifyBody(MobileApiSchema):
    tx_ref: str = Field(alias="txRef")
    purpose: str = "booking"
    booking_id: UUID | None = Field(default=None, alias="bookingId")
    remaining_balance: bool = Field(default=False, alias="remainingBalance")
    extra_payment: bool = Field(default=False, alias="extraPayment")


class ChapaInitializeRequest(MobileApiSchema):
    amount: float | None = None
    currency: str = "ETB"
    email: str | None = None
    first_name: str = Field(default="Customer", alias="firstName")
    last_name: str = Field(default="User", alias="lastName")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    tx_ref: str | None = Field(default=None, alias="txRef")
    callback_url: str | None = Field(default=None, alias="callbackUrl")
    return_url: str | None = Field(default=None, alias="returnUrl")
    purpose: str | None = None
    booking_id: UUID | None = Field(default=None, alias="bookingId")
    remaining_balance: bool = Field(default=False, alias="remainingBalance")
    extra_payment: bool = Field(default=False, alias="extraPayment")


class ChapaInitializeResponse(MobileApiSchema):
    status: str
    checkout_url: str = Field(serialization_alias="checkoutUrl")
    tx_ref: str = Field(serialization_alias="txRef")
    message: str | None = None
    amount: float | None = None
    base_amount: float | None = Field(default=None, serialization_alias="baseAmount")
    fee_amount: float | None = Field(default=None, serialization_alias="feeAmount")


class ChapaConfirmByRefRequest(MobileApiSchema):
    tx_ref: str = Field(alias="txRef", min_length=6, max_length=120)


class PaymentWriteResult(MobileApiSchema):
    purpose: str | None = None
    tx_ref: str | None = Field(default=None, serialization_alias="txRef")
    booking_id: str | None = Field(default=None, serialization_alias="bookingId")
    amount: Decimal | None = None
    created: bool | None = None
    status: str | None = None
    id: str | None = None
    reason: str | None = None
    provider_id: str | None = Field(default=None, serialization_alias="providerId")


class ActivationVerifyRequest(MobileApiSchema):
    tx_ref: str = Field(alias="txRef")
    provider_id: UUID = Field(alias="providerId")
    amount: float = 0.0


class SubscriptionPlanOut(MobileApiSchema):
    id: int
    title: str
    description: str | None = None
    price: float
    service_limit: int = Field(default=2, serialization_alias="serviceLimit")
    duration: str | None = "1 Month"
    plan_type: str = Field(default="tier", serialization_alias="planType")
    active: bool = True


class TierPurchaseInitiateRequest(MobileApiSchema):
    plan_id: int | None = Field(default=None, alias="planId")
    tier_max: int | None = Field(default=None, alias="tierMax")
    callback_url: str | None = Field(default=None, alias="callbackUrl")
    return_url: str | None = Field(default=None, alias="returnUrl")


class TierPaymentVerifyRequest(MobileApiSchema):
    tx_ref: str = Field(alias="txRef")
    provider_id: UUID | None = Field(default=None, alias="providerId")
    amount: float | None = None
    tier_max: int | None = Field(default=None, alias="tierMax")
    # Set by Next after Telebirr queryOrder succeeds; requires X-Zemen-Pay-Sig.
    skip_gateway_verify: bool = Field(default=False, alias="skipGatewayVerify")


class FeaturedPaymentVerifyRequest(MobileApiSchema):
    tx_ref: str = Field(alias="txRef")
    provider_id: UUID = Field(alias="providerId")
    service_id: UUID = Field(alias="serviceId")
    amount: float = 0.0
    user_id: UUID | None = Field(default=None, alias="userId")


class WalletTopupVerifyRequest(MobileApiSchema):
    """Credit wallet after gateway confirm. Telebirr uses skipGatewayVerify + X-Zemen-Pay-Sig."""

    tx_ref: str = Field(alias="txRef")
    amount: float
    account_type: str = Field(default="customer", alias="accountType")
    skip_gateway_verify: bool = Field(default=False, alias="skipGatewayVerify")
    # Auth user id — required for signed fulfill without a Bearer (Telebirr return loses session).
    user_id: UUID | None = Field(default=None, alias="userId")


class TelebirrInitializeRequest(MobileApiSchema):
    amount: float | None = None
    purpose: str = "wallet"
    return_url: str | None = Field(default=None, alias="returnUrl")
    return_path: str | None = Field(default=None, alias="returnPath")
    web_base_url: str | None = Field(default=None, alias="webBaseUrl")
    mode: str = "h5"
    provider_id: UUID | None = Field(default=None, alias="providerId")
    booking_id: UUID | None = Field(default=None, alias="bookingId")
    service_id: UUID | None = Field(default=None, alias="serviceId")
    remaining_balance: bool = Field(default=False, alias="remainingBalance")
    extra_payment: bool = Field(default=False, alias="extraPayment")
    email: str | None = None
    first_name: str | None = Field(default=None, alias="firstName")
    last_name: str | None = Field(default=None, alias="lastName")
    phone_number: str | None = Field(default=None, alias="phoneNumber")


class TelebirrInitializeResponse(MobileApiSchema):
    status: str
    checkout_url: str = Field(serialization_alias="checkoutUrl")
    raw_request: str = Field(serialization_alias="rawRequest")
    tx_ref: str = Field(serialization_alias="txRef")
    prepay_id: str = Field(serialization_alias="prepayId")
    merchant_app_id: str = Field(serialization_alias="merchantAppId")
    merch_code: str = Field(serialization_alias="merchCode")
    amount: str
    mode: str = "h5"


class TelebirrVerifyRequest(MobileApiSchema):
    tx_ref: str = Field(alias="txRef")
    purpose: str = "wallet"
    amount: float | None = None
    account_type: str = Field(default="customer", alias="accountType")
    provider_id: UUID | None = Field(default=None, alias="providerId")
    booking_id: UUID | None = Field(default=None, alias="bookingId")
    service_id: UUID | None = Field(default=None, alias="serviceId")
    tier_max: int | None = Field(default=None, alias="tierMax")
    remaining_balance: bool = Field(default=False, alias="remainingBalance")
    extra_payment: bool = Field(default=False, alias="extraPayment")


class TelebirrNotifyAck(MobileApiSchema):
    success: bool
    message: str
    merch_order_id: str | None = Field(default=None, serialization_alias="merchOrderId")


class PaymentSettingsOut(MobileApiSchema):
    chapa_public_key: str = Field(serialization_alias="chapaPublicKey")
    is_test: bool = Field(serialization_alias="isTest")
    currency: str = "ETB"
    payment_methods: list[str] = Field(default_factory=list, serialization_alias="paymentMethods")


class CountryTaxOut(MobileApiSchema):
    id: int
    name: str | None = None
    country: str | None = None
    value: float
    type: str | None = "percentage"
    is_fix: bool = False
    active: bool = True


class BankOut(MobileApiSchema):
    id: str
    name: str
    code: str
    swift: str | None = None
    acct_length: int | None = Field(default=None, serialization_alias="acctLength")
    is_rtgs: bool | None = Field(default=None, serialization_alias="isRtgs")
    is_mobilemoney: bool | None = Field(default=None, serialization_alias="isMobileMoney")


class WithdrawalCreateBody(MobileApiSchema):
    amount: Decimal
    payment_method_id: UUID | None = Field(default=None, alias="paymentMethodId")
    note: str | None = None
