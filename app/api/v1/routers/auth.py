"""Authentication, Session, and OTP endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.auth import (
    AuthMeResponse,
    AuthSessionResponse,
    ChangePasswordRequest,
    CheckPhoneRequest,
    CheckPhoneResponse,
    CustomerSignupRequest,
    LoginRequest,
    OtpSendResponse,
    OtpVerifyResponse,
    PhoneResetPasswordRequest,
    PlainSmsRequest,
    ProviderSignupRequest,
    RefreshTokenRequest,
    SendOtpRequest,
    SuccessMessageResponse,
    VerifyOtpRequest,
)
from app.core.security.deps import RequireAuth, RequireCustomer
from app.core.services.auth_service import AuthService
from app.persistence.repositories.auth_repo import AuthRepository
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.handyman_repo import HandymanRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/auth", tags=["Auth"])
sms_compat_router = APIRouter(prefix="/sms", tags=["SMS"])


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthService:
    return AuthService(
        auth_repo=AuthRepository(db),
        customer_repo=CustomerRepository(db),
        provider_repo=ProviderRepository(db),
        handyman_repo=HandymanRepository(db),
    )


# ======================== Customer & Provider Registration ========================


@router.post(
    "/signup/customer",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Customer",
    description="Registers a customer user, creates profile and wallet, and issues JWT tokens.",
)
async def signup_customer(
    body: CustomerSignupRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    session = await service.signup_customer(body.to_domain())
    return AuthSessionResponse.model_validate(session)


@router.post(
    "/signup/provider",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Provider",
    description="Registers a provider user, creates profile, and issues JWT tokens.",
)
async def signup_provider(
    body: ProviderSignupRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    session = await service.signup_provider(body.to_domain())
    return AuthSessionResponse.model_validate(session)


# ======================== Login Endpoints ========================


@router.post(
    "/login/customer",
    response_model=AuthSessionResponse,
    summary="Customer Login",
)
async def login_customer(
    body: LoginRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    session = await service.login(
        identifier=body.email or body.phone or "",
        password=body.password,
        expected_role="customer",
    )
    return AuthSessionResponse.model_validate(session)


@router.post(
    "/login/provider",
    response_model=AuthSessionResponse,
    summary="Provider Login",
)
async def login_provider(
    body: LoginRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    session = await service.login(
        identifier=body.email or body.phone or "",
        password=body.password,
        expected_role="provider",
    )
    return AuthSessionResponse.model_validate(session)


# ======================== Pluggable SMS & OTP ========================


@router.post(
    "/otp/send",
    response_model=OtpSendResponse,
    summary="Send Phone OTP",
    description="Generate and dispatch an OTP via the configured SMS provider.",
)
@sms_compat_router.post("/send-otp", response_model=OtpSendResponse)
@sms_compat_router.post("/secure/send-otp", response_model=OtpSendResponse)
async def send_otp(
    body: SendOtpRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> OtpSendResponse:
    target_phone = body.recipient or body.phone or ""
    verification_id = await service.send_phone_otp(
        phone=target_phone,
        message_prefix=body.message_prefix,
        ttl_seconds=body.ttl,
        code_length=body.code_length,
    )
    return OtpSendResponse(
        success=True,
        verification_id=verification_id,
        message="Verification code dispatched successfully.",
    )


@router.post(
    "/otp/verify",
    response_model=OtpVerifyResponse,
    summary="Verify Phone OTP",
)
@sms_compat_router.post("/verify-otp", response_model=OtpVerifyResponse)
@sms_compat_router.post("/secure/verify-otp", response_model=OtpVerifyResponse)
async def verify_otp(
    body: VerifyOtpRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> OtpVerifyResponse:
    target_phone = body.recipient or body.phone or ""
    await service.verify_phone_otp(
        phone=target_phone,
        code=body.code,
        verification_id=body.verification_id,
    )
    return OtpVerifyResponse(success=True, message="Verification successful.")


@router.post(
    "/sms/send",
    response_model=SuccessMessageResponse,
    summary="Send Plain SMS",
)
@sms_compat_router.post("/send", response_model=SuccessMessageResponse)
async def send_plain_sms(
    body: PlainSmsRequest,
    ctx: RequireAuth,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> SuccessMessageResponse:
    await service.send_plain_sms(recipient=body.recipient, message=body.message)
    return SuccessMessageResponse(success=True, message="SMS sent successfully.")


# ======================== Password Management ========================


@router.post(
    "/password/reset/check-phone",
    response_model=CheckPhoneResponse,
    summary="Check Phone for Password Reset",
)
async def check_phone_for_reset(
    body: CheckPhoneRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> CheckPhoneResponse:
    exists = await service.check_phone_registered(body.phone, role=body.role)
    return CheckPhoneResponse(
        success=True,
        exists=exists,
        message=(
            "Phone number is registered."
            if exists
            else "Phone number is not registered."
        ),
    )


@router.post(
    "/password/reset/phone",
    response_model=SuccessMessageResponse,
    summary="Reset Password with Phone OTP",
)
async def reset_password_by_phone(
    body: PhoneResetPasswordRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> SuccessMessageResponse:
    await service.reset_password_by_phone(
        phone=body.phone,
        code=body.code,
        new_password=body.new_password,
        verification_id=body.verification_id,
        role=body.role,
    )
    return SuccessMessageResponse(success=True, message="Password reset successfully.")


@router.post(
    "/password/change",
    response_model=SuccessMessageResponse,
    summary="Change Password",
)
async def change_password(
    body: ChangePasswordRequest,
    ctx: RequireAuth,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> SuccessMessageResponse:
    await service.change_password(
        user_id=ctx.user_id,
        old_password=body.old_password,
        new_password=body.new_password,
    )
    return SuccessMessageResponse(success=True, message="Password changed successfully.")


# ======================== Session & Account Lifecycle ========================


@router.get(
    "/me",
    response_model=AuthMeResponse,
    summary="Current session profile introspection",
)
async def auth_me(ctx: RequireAuth) -> AuthMeResponse:
    return AuthMeResponse(
        user_id=ctx.user_id,
        email=ctx.email,
        roles=list(ctx.roles),
        customer_id=ctx.customer_id,
        provider_id=ctx.provider_id,
        handyman_id=ctx.handyman_id,
    )


@router.post(
    "/session/restore",
    response_model=AuthSessionResponse,
    summary="Restore active session for authenticated user",
)
async def restore_session(
    ctx: RequireAuth,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    session = await service.restore_session(ctx.user_id)
    return AuthSessionResponse.model_validate(session)


@router.post(
    "/refresh",
    response_model=AuthSessionResponse,
    summary="Refresh Access Token",
    description="Exchange a valid refresh token for a new access and refresh token pair.",
)
async def refresh_token(
    body: RefreshTokenRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    session = await service.refresh_session(body.refresh_token)
    return AuthSessionResponse.model_validate(session)


@router.post(
    "/logout",
    response_model=SuccessMessageResponse,
    summary="Sign Out / Revoke Session",
)
async def logout(
    ctx: RequireAuth,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> SuccessMessageResponse:
    await service.logout(ctx.user_id)
    return SuccessMessageResponse(success=True, message="Successfully logged out.")


@router.delete(
    "/account",
    response_model=SuccessMessageResponse,
    summary="Delete Customer Account",
)
async def delete_customer_account(
    ctx: RequireCustomer,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> SuccessMessageResponse:
    assert ctx.customer_id is not None
    await service.delete_customer_account(user_id=ctx.user_id, customer_id=ctx.customer_id)
    return SuccessMessageResponse(success=True, message="Account successfully deleted.")
