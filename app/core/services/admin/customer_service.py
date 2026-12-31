"""Service for Admin Customer management and actions."""

from __future__ import annotations

import secrets
import string
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from app.core.auth.hashing import hash_password
from app.core.notifications.fcm import FCMService, get_fcm_service
from app.core.security.admin_deps import AdminContext
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.user_account_service import (
    build_customer_account_sms,
    dispatch_password_sms,
)
from app.core.utils.phone import normalize_ethiopian_phone
from app.domain.customer import (
    CustomerDomain,
    CustomerJobRequestItemDomain,
    CustomerStatsDomain,
)
from app.domain.provider import ProviderBookingHistoryItemDomain, ProviderDomain
from app.domain.verification import (
    CustomerDocumentRequestDomain,
    CustomerVerifyDocumentDomain,
    DocumentDeliveryDomain,
)
from app.persistence.repositories.auth_repo import AuthRepository
from app.persistence.repositories.customer_document_request_repo import (
    CustomerDocumentRequestRepository,
)
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.customer_verify_document_repo import (
    CustomerVerifyDocumentRepository,
)
from app.persistence.repositories.document_delivery_repo import DocumentDeliveryRepository
from app.persistence.repositories.document_repo import DocumentTypeRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.models.booking import BookedService
from app.persistence.sqlalchemy.models.identity import Customer, Provider
from app.persistence.sqlalchemy.models.users import User


def _local_ethiopian_phone(phone: str) -> str | None:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 9 and digits.startswith("9"):
        return digits
    if len(digits) == 10 and digits.startswith("09"):
        return digits[1:]
    if len(digits) == 12 and digits.startswith("251") and digits[3] == "9":
        return digits[3:]
    if len(digits) == 13 and digits.startswith("2510") and digits[4] == "9":
        return digits[4:]
    return None


def _phone_login_email(local9: str) -> str:
    return f"251{local9}@phone.zemen.app"


def _generate_slug(base: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in base.lower()).strip("-")
    suffix = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(4))
    return f"{cleaned}-{suffix}" if cleaned else f"cust-{suffix}"


def _generate_temp_password(length: int = 10) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


class CustomerAdminService:
    def __init__(
        self,
        customer_repo: CustomerRepository,
        provider_repo: ProviderRepository,
        audit_service: AdminAuditService,
        fcm_service: FCMService | None = None,
        auth_repo: AuthRepository | None = None,
        delivery_repo: DocumentDeliveryRepository | None = None,
        request_repo: CustomerDocumentRequestRepository | None = None,
        verify_repo: CustomerVerifyDocumentRepository | None = None,
        doc_type_repo: DocumentTypeRepository | None = None,
    ) -> None:
        self.customer_repo = customer_repo
        self.provider_repo = provider_repo
        self.audit_service = audit_service
        self.fcm_service = fcm_service or get_fcm_service()
        self.auth_repo = auth_repo or AuthRepository(customer_repo.session)
        self.delivery_repo = delivery_repo or DocumentDeliveryRepository(customer_repo.session)
        self.request_repo = request_repo or CustomerDocumentRequestRepository(customer_repo.session)
        self.verify_repo = verify_repo or CustomerVerifyDocumentRepository(customer_repo.session)
        self.doc_type_repo = doc_type_repo or DocumentTypeRepository(customer_repo.session)

    async def list_customers(self, include_archived: bool = True) -> list[CustomerDomain]:
        return await self.customer_repo.list_customers(include_archived=include_archived)

    async def list_by_provider(self, provider_id: UUID) -> list[CustomerDomain]:
        return await self.customer_repo.list_by_provider_id(provider_id)

    async def get_customer(self, customer_id: UUID) -> tuple[CustomerDomain, CustomerStatsDomain]:
        c = await self.customer_repo.get_by_id(customer_id)
        if not c:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
        stats = await self.customer_repo.get_stats(customer_id)
        return c, stats

    async def create_customer(
        self,
        first_name: str,
        last_name: str,
        phone: str,
        email: str | None = None,
        country_code: str | None = "+251",
        password: str | None = None,
        admin_note: str | None = None,
        ctx: AdminContext | None = None,
    ) -> tuple[CustomerDomain, str, dict[str, Any]]:
        clean_email = email.strip().lower() if email and email.strip() else None
        clean_phone = normalize_ethiopian_phone(phone)
        if not clean_phone:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phone number is required",
            )
        clean_note = admin_note.strip() if admin_note and admin_note.strip() else None

        if clean_email:
            existing = await self.customer_repo.get_by_email(clean_email)
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Customer with email '{clean_email}' already exists",
                )
            existing_user = await self.auth_repo.get_by_email(clean_email, role="customer")
            if existing_user:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Customer with email '{clean_email}' already exists",
                )

        existing_phone = await self.customer_repo.get_by_phone(clean_phone)
        if existing_phone:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Customer with phone '{clean_phone}' already exists",
            )
        existing_phone_user = await self.auth_repo.get_by_phone(clean_phone, role="customer")
        if existing_phone_user:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Customer with phone '{clean_phone}' already exists",
            )

        temp_pwd = password or _generate_temp_password()
        hashed_pwd = hash_password(temp_pwd)

        user_id = uuid4()
        now = datetime.now(timezone.utc)
        user_entity = User(
            id=user_id,
            role="customer",
            email=clean_email,
            phone=clean_phone,
            hashed_password=hashed_pwd,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.customer_repo.session.add(user_entity)
        # Flush User before inserting Customer so fk_customer_user_id is satisfied (autoflush=False).
        await self.customer_repo.session.flush()

        base_name = f"{first_name} {last_name}".strip()
        slug = _generate_slug(base_name)
        for _ in range(25):
            slug_exists = await self.customer_repo.get_by_slug(slug)
            if not slug_exists:
                break
            slug = _generate_slug(base_name)

        customer_id = uuid4()
        customer_entity = Customer(
            id=customer_id,
            user_id=user_id,
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            phone=clean_phone,
            email=clean_email,
            country_code=country_code,
            user_name=base_name,
            slug=slug,
            active=True,
            wallet_amount=Decimal("0.0"),
            signup_source="admin",
            admin_note=clean_note,
            created_at=now,
            updated_at=now,
        )
        domain = await self.customer_repo.create(customer_entity)

        sms_message = build_customer_account_sms(first_name=first_name, password=temp_pwd)
        sms_result = await dispatch_password_sms(clean_phone, sms_message)

        await self.audit_service.log_action(
            action="create",
            resource_type="customer",
            resource_id=str(domain.id),
            summary=f"Created customer '{domain.full_name}' ({domain.phone})",
            ctx=ctx,
            metadata={"sms_sent": sms_result["sent"]},
        )

        return domain, temp_pwd, sms_result

    async def update_customer_note(
        self,
        customer_id: UUID,
        admin_note: str | None,
        ctx: AdminContext | None = None,
    ) -> CustomerDomain:
        updated = await self.customer_repo.update_note(customer_id, admin_note)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        await self.audit_service.log_action(
            action="update",
            resource_type="customer.note",
            resource_id=str(customer_id),
            summary=f"Updated admin note for customer '{updated.full_name}'",
            ctx=ctx,
        )
        return updated

    async def archive_customer(
        self,
        customer_id: UUID,
        action: str,
        ctx: AdminContext | None = None,
    ) -> CustomerDomain:
        should_archive = action == "archive"
        updated = await self.customer_repo.archive(customer_id, should_archive)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        act_name = "archive" if should_archive else "restore"
        await self.audit_service.log_action(
            action=act_name,
            resource_type="customer",
            resource_id=str(customer_id),
            summary=f"{act_name.capitalize()}d customer '{updated.full_name}'",
            ctx=ctx,
        )
        return updated

    async def delete_customer(
        self,
        customer_id: UUID,
        ctx: AdminContext | None = None,
    ) -> None:
        c, _ = await self.get_customer(customer_id)
        deleted = await self.customer_repo.delete(customer_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        if c.user_id is not None:
            await self.auth_repo.soft_delete_user_if_unlinked(c.user_id)

        await self.audit_service.log_action(
            action="delete",
            resource_type="customer",
            resource_id=str(customer_id),
            summary=f"Deleted customer '{c.full_name}'",
            ctx=ctx,
        )

    async def convert_to_provider(
        self,
        customer_id: UUID,
        ctx: AdminContext | None = None,
    ) -> ProviderDomain:
        customer, _ = await self.get_customer(customer_id)

        # Check if provider already exists for this email or user_id
        if customer.email:
            existing_p = await self.provider_repo.get_by_email(customer.email)
            if existing_p:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Provider profile already exists for this customer",
                )

        now = datetime.now(timezone.utc)
        user_id = customer.user_id or uuid4()
        prov_id = uuid4()
        slug = _generate_slug(customer.full_name)

        provider_entity = Provider(
            id=prov_id,
            user_id=user_id,
            email=customer.email,
            first_name=customer.first_name,
            last_name=customer.last_name,
            user_name=customer.full_name,
            phone_number=customer.phone,
            country_code=customer.country_code or "+251",
            slug=slug,
            active=True,
            activation_paid=False,
            service_tier_max=0,
            signup_source="converted_from_customer",
            provider_type="individual",
            company_verification_status="not_submitted",
            verified_subcategory_ids=[],
            social_links={},
            created_at=now,
            updated_at=now,
        )
        provider_domain = await self.provider_repo.create(provider_entity)

        await self.audit_service.log_action(
            action="convert_to_provider",
            resource_type="customer",
            resource_id=str(customer_id),
            summary=f"Converted customer '{customer.full_name}' into provider '{provider_domain.full_name}'",
            metadata={"new_provider_id": str(provider_domain.id)},
            ctx=ctx,
        )
        return provider_domain

    async def list_customer_bookings(
        self,
        customer_id: UUID,
    ) -> list[ProviderBookingHistoryItemDomain]:
        customer, _ = await self.get_customer(customer_id)
        from sqlalchemy import select

        stmt = (
            select(BookedService)
            .where(
                BookedService.customer_id == customer_id,
                BookedService.is_archived.is_(False),
            )
            .order_by(BookedService.created_at.desc())
        )
        res = await self.customer_repo.session.execute(stmt)
        entities = res.scalars().all()
        return [
            ProviderBookingHistoryItemDomain(
                id=e.id,
                service_name=e.service_name,
                status=e.status,
                payment_status=e.payment_status,
                payment_completed=e.payment_completed,
                amount=float(e.total_amount or e.price or 0),
                created_at=e.created_at,
                booking_date=e.booking_date,
                customer_id=e.customer_id,
                customer_name=customer.full_name,
                hire_stage=e.hire_stage,
                note=e.description,
                follow_up=e.admin_note,
            )
            for e in entities
        ]

    async def list_customer_job_requests(
        self,
        customer_id: UUID,
    ) -> list[CustomerJobRequestItemDomain]:
        await self.get_customer(customer_id)
        return await self.customer_repo.list_job_requests(customer_id)

    async def resolve_booker(self) -> CustomerDomain:
        booker = await self.customer_repo.resolve_booker()
        if not booker:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No default admin booker customer available",
            )
        return booker

    async def get_push_readiness(self, customer_id: UUID) -> dict[str, Any]:
        c, _ = await self.get_customer(customer_id)
        has_fcm = bool(c.fcm_token)
        has_phone = bool(c.phone)
        return {
            "fcm_registered": has_fcm,
            "can_send": has_fcm,
            "reason": None if has_fcm else "Customer has no registered FCM device token",
            "name": c.full_name,
            "sms_ready": has_phone,
            "sms_recipient": c.phone,
            "debug": {
                "customer_id": str(customer_id),
                "user_id": str(c.user_id) if c.user_id else None,
            },
        }

    async def send_customer_push(
        self,
        customer_id: UUID,
        title: str,
        body: str,
        route: str | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        c, _ = await self.get_customer(customer_id)
        if not c.fcm_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Customer has no registered FCM device token",
            )
        data = {"route": route} if route else {}
        res = await self.fcm_service.send_to_token(
            token=c.fcm_token,
            title=title,
            body=body,
            data=data,
        )
        await self.audit_service.log_action(
            action="send_push",
            resource_type="customer",
            resource_id=str(customer_id),
            summary=f"Sent push notification '{title}' to customer {c.full_name}",
            ctx=ctx,
        )
        return res

    async def create_bulk_leads(
        self,
        leads: list[dict[str, Any]],
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        if not leads:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="leads array is required")
        if len(leads) > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At most 100 leads per request",
            )

        created: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc)

        for index, lead in enumerate(leads):
            first_name = str(lead.get("first_name") or "").strip()
            last_name = str(lead.get("last_name") or "").strip()
            phone_raw = str(lead.get("phone") or "").strip()
            signup_source = str(lead.get("signup_source") or "").strip() or None
            address = lead.get("address")
            admin_note = str(lead.get("admin_note") or "").strip() or None

            if not first_name:
                failed.append({"index": index, "error": "first_name is required"})
                continue
            if not phone_raw:
                failed.append({"index": index, "error": "phone is required"})
                continue

            local_phone = _local_ethiopian_phone(phone_raw)
            if not local_phone:
                failed.append({"index": index, "phone": phone_raw, "error": "Invalid Ethiopian phone number"})
                continue

            existing = await self.customer_repo.get_by_phone(local_phone)
            if existing:
                failed.append(
                    {
                        "index": index,
                        "phone": local_phone,
                        "error": "A customer with this phone already exists",
                    }
                )
                continue

            email = _phone_login_email(local_phone)
            existing_email = await self.customer_repo.get_by_email(email)
            if existing_email:
                failed.append(
                    {
                        "index": index,
                        "phone": local_phone,
                        "error": "A customer with this phone/email already exists",
                    }
                )
                continue

            customer_id = uuid4()
            entity = Customer(
                id=customer_id,
                user_id=None,
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone=local_phone,
                country_code="+251",
                wallet_amount=Decimal("0.0"),
                signup_source=signup_source,
                address=address,
                admin_note=admin_note,
                active=True,
                created_at=now,
                updated_at=now,
            )
            domain = await self.customer_repo.create(entity)
            created.append(
                {
                    "id": str(domain.id),
                    "user_id": None,
                    "first_name": domain.first_name,
                    "last_name": domain.last_name,
                    "email": domain.email,
                    "phone": domain.phone,
                    "country_code": domain.country_code,
                    "signup_source": domain.signup_source,
                    "address": domain.address,
                    "admin_note": domain.admin_note,
                    "created_at": domain.created_at.isoformat() if domain.created_at else None,
                }
            )

        if created:
            await self.audit_service.log_action(
                action="customers.bulk_leads_create",
                resource_type="customer",
                resource_id=",".join(c["id"] for c in created)[:200],
                summary=f"Created {len(created)} lead customer(s)"
                + (f" ({len(failed)} failed)" if failed else ""),
                ctx=ctx,
                metadata={
                    "created_count": len(created),
                    "failed_count": len(failed),
                    "created_ids": [c["id"] for c in created],
                },
            )

        return {"created": created, "failed": failed, "ok": len(failed) == 0}

    async def register_lead(
        self,
        customer_id: UUID,
        password: str | None = None,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        customer, _ = await self.get_customer(customer_id)
        if customer.user_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Customer is already registered",
            )
        first_name = (customer.first_name or "").strip()
        if not first_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Customer first_name is required to register",
            )
        phone_raw = (customer.phone or "").strip()
        if not phone_raw:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Customer phone is required to send login SMS",
            )

        local_phone = _local_ethiopian_phone(phone_raw) or _local_ethiopian_phone(
            normalize_ethiopian_phone(phone_raw)
        )
        if not local_phone:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Ethiopian phone number",
            )

        email = (customer.email or "").strip().lower() or _phone_login_email(local_phone)
        temp_pwd = (password or "").strip() or _generate_temp_password()
        if len(temp_pwd) < 6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="password must be at least 6 characters",
            )

        user_id = uuid4()
        now = datetime.now(timezone.utc)
        recipient = normalize_ethiopian_phone(local_phone)
        if await self.auth_repo.get_by_email(email, role="customer") or await self.auth_repo.get_by_phone(
            recipient, role="customer"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A customer account with this email or phone already exists",
            )
        self.customer_repo.session.add(
            User(
                id=user_id,
                role="customer",
                email=email,
                phone=recipient,
                hashed_password=hash_password(temp_pwd),
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )
        # Flush User before updating Customer.user_id so fk_customer_user_id is satisfied.
        await self.customer_repo.session.flush()

        updated = await self.customer_repo.update_customer(
            customer_id,
            {
                "user_id": user_id,
                "email": email,
                "phone": local_phone,
                "country_code": customer.country_code or "+251",
                "login_type": "email",
            },
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        sms_message = build_customer_account_sms(first_name=first_name, password=temp_pwd)
        sms_result = await dispatch_password_sms(recipient, sms_message)
        sent = sms_result["sent"]

        await self.audit_service.log_action(
            action="customers.register",
            resource_type="customer",
            resource_id=str(customer_id),
            summary=f"Registered lead customer {first_name} ({local_phone}) and sent login SMS",
            ctx=ctx,
            metadata={"user_id": str(user_id), "sms_sent": sent},
        )

        return {
            "data": {
                "id": str(updated.id),
                "user_id": str(updated.user_id) if updated.user_id else None,
                "first_name": updated.first_name,
                "last_name": updated.last_name,
                "email": updated.email,
                "phone": updated.phone,
                "country_code": updated.country_code,
                "signup_source": updated.signup_source,
                "address": updated.address,
                "admin_note": updated.admin_note,
                "created_at": updated.created_at.isoformat() if updated.created_at else None,
            },
            "temporaryPassword": temp_pwd,
            "sms": sms_result,
        }

    # Document Deliveries
    async def list_document_deliveries(self, customer_id: UUID) -> list[DocumentDeliveryDomain]:
        await self.get_customer(customer_id)
        return await self.delivery_repo.list_for_recipient("customer", customer_id)

    async def send_document_delivery(
        self,
        customer_id: UUID,
        document_id: UUID,
        delivery_type: str = "keep_digital",
        note: str | None = None,
        ctx: AdminContext | None = None,
    ) -> tuple[DocumentDeliveryDomain, dict[str, Any]]:
        customer, _ = await self.get_customer(customer_id)
        admin_id = ctx.admin_id if ctx else None
        delivery = await self.delivery_repo.create_delivery(
            document_id=document_id,
            recipient_type="customer",
            recipient_id=customer_id,
            sent_by=admin_id,
            delivery_type=delivery_type,
            note=note,
        )

        push_res: dict[str, Any] = {"sent": False}
        if customer.fcm_token:
            title = (
                "Document Signature Required"
                if delivery_type == "signature_required"
                else "New Document Shared"
            )
            body = f"Admin has shared '{delivery.document_title or 'a document'}' with you."
            push_res = await self.fcm_service.send_to_token(
                token=customer.fcm_token,
                title=title,
                body=body,
                data={"route": "/documents", "delivery_id": str(delivery.id)},
            )

        await self.audit_service.log_action(
            action="create",
            resource_type="document_delivery",
            resource_id=str(delivery.id),
            summary=f"Sent document '{delivery.document_title}' ({delivery_type}) to customer {customer.full_name}",
            ctx=ctx,
        )
        return delivery, push_res

    async def _get_signed_delivery(
        self, customer_id: UUID, delivery_id: UUID
    ) -> DocumentDeliveryDomain:
        delivery = await self.delivery_repo.get_for_recipient(
            delivery_id, "customer", customer_id
        )
        if not delivery:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document delivery not found",
            )
        if delivery.delivery_type != "signature_required" or not delivery.signed_document_url:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No signed copy has been submitted for this delivery",
            )
        return delivery

    async def approve_document_delivery(
        self,
        customer_id: UUID,
        delivery_id: UUID,
        ctx: AdminContext | None = None,
    ) -> tuple[DocumentDeliveryDomain, dict[str, Any]]:
        customer, _ = await self.get_customer(customer_id)
        existing = await self._get_signed_delivery(customer_id, delivery_id)
        if existing.status not in ("signed_uploaded", "rejected", "approved"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only submitted signed copies can be approved",
            )

        updated = await self.delivery_repo.review_signed(
            delivery_id, "customer", customer_id, approved=True
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document delivery not found",
            )

        push_res: dict[str, Any] = {"sent": False}
        if customer.fcm_token:
            title = "Signed Document Approved"
            body = f"Your signed copy of '{updated.document_title or 'document'}' was approved."
            push_res = await self.fcm_service.send_to_token(
                token=customer.fcm_token,
                title=title,
                body=body,
                data={
                    "route": "/documents",
                    "delivery_id": str(updated.id),
                    "event": "document_delivery_approved",
                },
            )

        await self.audit_service.log_action(
            action="approve",
            resource_type="document_delivery",
            resource_id=str(delivery_id),
            summary=f"Approved signed document '{updated.document_title}' for customer {customer.full_name}",
            ctx=ctx,
        )
        return updated, push_res

    async def reject_document_delivery(
        self,
        customer_id: UUID,
        delivery_id: UUID,
        rejection_reason: str,
        ctx: AdminContext | None = None,
    ) -> tuple[DocumentDeliveryDomain, dict[str, Any]]:
        reason = rejection_reason.strip()
        if not reason:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Rejection reason is required",
            )
        customer, _ = await self.get_customer(customer_id)
        existing = await self._get_signed_delivery(customer_id, delivery_id)
        if existing.status not in ("signed_uploaded", "approved", "rejected"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only submitted signed copies can be rejected",
            )

        updated = await self.delivery_repo.review_signed(
            delivery_id,
            "customer",
            customer_id,
            approved=False,
            rejection_reason=reason,
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document delivery not found",
            )

        push_res: dict[str, Any] = {"sent": False}
        if customer.fcm_token:
            title = "Signed Document Rejected"
            body = (
                f"Your signed copy of '{updated.document_title or 'document'}' was rejected: "
                f"{reason}"
            )
            push_res = await self.fcm_service.send_to_token(
                token=customer.fcm_token,
                title=title,
                body=body,
                data={
                    "route": "/documents",
                    "delivery_id": str(updated.id),
                    "event": "document_delivery_rejected",
                    "reason": reason,
                },
            )

        await self.audit_service.log_action(
            action="reject",
            resource_type="document_delivery",
            resource_id=str(delivery_id),
            summary=f"Rejected signed document '{updated.document_title}' for customer {customer.full_name}. Reason: {reason}",
            metadata={"rejection_reason": reason},
            ctx=ctx,
        )
        return updated, push_res

    # Document Submission Requests
    async def list_document_requests(self, customer_id: UUID) -> list[CustomerDocumentRequestDomain]:
        await self.get_customer(customer_id)
        return await self.request_repo.list_for_customer(customer_id)

    async def create_document_request(
        self,
        customer_id: UUID,
        document_id: UUID,
        note: str | None = None,
        ctx: AdminContext | None = None,
    ) -> tuple[CustomerDocumentRequestDomain, dict[str, Any]]:
        customer, _ = await self.get_customer(customer_id)
        doc_type = await self.doc_type_repo.get_active_by_id(document_id)
        if doc_type is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Document type '{document_id}' does not exist or is inactive.",
            )

        admin_id = ctx.admin_id if ctx else None
        req = await self.request_repo.create_request(
            customer_id=customer_id,
            document_id=document_id,
            requested_by=admin_id,
            note=note,
        )

        push_res: dict[str, Any] = {"sent": False}
        if customer.fcm_token:
            title = "Document Submission Requested"
            body = f"Admin requested '{req.document_name or 'a document'}' for verification."
            push_res = await self.fcm_service.send_to_token(
                token=customer.fcm_token,
                title=title,
                body=body,
                data={"route": "/documents", "request_id": str(req.id)},
            )

        await self.audit_service.log_action(
            action="create",
            resource_type="customer_document_request",
            resource_id=str(req.id),
            summary=f"Requested document '{req.document_name or document_id}' from customer {customer.full_name}",
            ctx=ctx,
        )
        return req, push_res

    # Customer Verification Documents Review
    async def list_verify_documents(self, customer_id: UUID) -> list[CustomerVerifyDocumentDomain]:
        await self.get_customer(customer_id)
        return await self.verify_repo.list_by_customer(customer_id)

    async def approve_verify_document(
        self,
        doc_id: UUID,
        ctx: AdminContext | None = None,
    ) -> CustomerVerifyDocumentDomain:
        doc = await self.verify_repo.get_enriched_by_id(doc_id)
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        updated = await self.verify_repo.update_verification_status(
            doc_id, is_verify=True, rejection_reason=None
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        await self.audit_service.log_action(
            action="verify",
            resource_type="customer_verify_document",
            resource_id=str(doc_id),
            summary=f"Approved document '{doc.document_name or doc.id}' for customer {doc.customer_name or doc.customer_id}",
            ctx=ctx,
        )
        return updated

    async def reject_verify_document(
        self,
        doc_id: UUID,
        rejection_reason: str,
        ctx: AdminContext | None = None,
    ) -> CustomerVerifyDocumentDomain:
        doc = await self.verify_repo.get_enriched_by_id(doc_id)
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        updated = await self.verify_repo.update_verification_status(
            doc_id, is_verify=False, rejection_reason=rejection_reason
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        customer = await self.customer_repo.get_by_id(doc.customer_id)
        if customer and customer.fcm_token:
            title = "Document Rejected"
            body = f"Your document '{doc.document_name or 'verification document'}' was rejected: {rejection_reason}"
            await self.fcm_service.send_to_token(
                token=customer.fcm_token,
                title=title,
                body=body,
                data={
                    "route": "/documents",
                    "event": "document_rejected",
                    "document_id": str(doc.document_id) if doc.document_id else "",
                    "reason": rejection_reason,
                },
            )

        await self.audit_service.log_action(
            action="reject",
            resource_type="customer_verify_document",
            resource_id=str(doc_id),
            summary=f"Rejected document '{doc.document_name or doc.id}' for customer {doc.customer_name or doc.customer_id}. Reason: {rejection_reason}",
            metadata={"rejection_reason": rejection_reason},
            ctx=ctx,
        )
        return updated

