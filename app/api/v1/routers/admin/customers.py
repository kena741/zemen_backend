"""Admin Customers API router."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.admin.requests.customers import (
    ArchiveCustomerRequest,
    BulkLeadsRequest,
    CreateCustomerRequest,
    RegisterCustomerRequest,
    RejectCustomerVerifyDocumentRequest,
    SendCustomerPushRequest,
    UpdateCustomerNoteRequest,
)
from app.api.v1.schemas.admin.requests.providers import (
    CreateDocumentRequestBody,
    RejectDocumentDeliveryRequest,
    SendDocumentDeliveryRequest,
)
from app.api.v1.schemas.admin.responses.customers import (
    CustomerCreateResponse,
    CustomerDetailResponse,
    CustomerDocumentRequestItemResponse,
    CustomerDocumentRequestListResponse,
    CustomerDocumentRequestSendResponse,
    CustomerItemResponse,
    CustomerJobRequestItemResponse,
    CustomerJobRequestListResponse,
    CustomerListResponse,
    CustomerSmsResult,
    CustomerStatsResponse,
    CustomerVerifyDocumentItemResponse,
    CustomerVerifyDocumentListResponse,
    CustomerVerifyDocumentSingleResponse,
)
from app.api.v1.schemas.admin.responses.providers import (
    DocumentDeliveryItemResponse,
    DocumentDeliveryListResponse,
    DocumentDeliveryReviewResponse,
    DocumentDeliverySendResponse,
    ProviderBookingHistoryItemResponse,
    ProviderItemResponse,
    ProviderPushDispatchResult,
    ProviderSingleResponse,
    ProviderWalletHistoryResponse,
    ProviderWalletStatsResponse,
    PushReadinessResponse,
)
from app.core.security.admin_deps import (
    AdminContext,
    require_admin_permission,
)
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.admin.customer_service import CustomerAdminService
from app.persistence.repositories.activity_log_repo import ActivityLogRepository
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
from app.persistence.repositories.provider_wallet_repo import ProviderWalletRepository
from app.persistence.sqlalchemy.deps import get_db

router = APIRouter(prefix="/admin", tags=["admin-customers"])

Db = Annotated[AsyncSession, Depends(get_db)]
CanReadCustomers = Annotated[AdminContext, Depends(require_admin_permission("customers:read"))]
CanWriteCustomers = Annotated[AdminContext, Depends(require_admin_permission("customers:write"))]
CanReadFinance = Annotated[AdminContext, Depends(require_admin_permission("finance:read"))]
CanWritePush = Annotated[AdminContext, Depends(require_admin_permission("notifications:write"))]


def _get_customer_services(
    db: AsyncSession,
) -> tuple[CustomerAdminService, ProviderWalletRepository]:
    audit_repo = ActivityLogRepository(db)
    audit_service = AdminAuditService(audit_repo)
    cust_repo = CustomerRepository(db)
    prov_repo = ProviderRepository(db)
    wallet_repo = ProviderWalletRepository(db)

    service = CustomerAdminService(
        customer_repo=cust_repo,
        provider_repo=prov_repo,
        audit_service=audit_service,
        auth_repo=AuthRepository(db),
        delivery_repo=DocumentDeliveryRepository(db),
        request_repo=CustomerDocumentRequestRepository(db),
        verify_repo=CustomerVerifyDocumentRepository(db),
        doc_type_repo=DocumentTypeRepository(db),
    )
    return service, wallet_repo


@router.get(
    "/customers",
    response_model=CustomerListResponse,
    operation_id="admin_customers_list",
    summary="List all customers",
)
async def list_customers(
    _: CanReadCustomers,
    db: Db,
    include_archived: bool = Query(default=True, alias="includeArchived"),
) -> CustomerListResponse:
    service, _ = _get_customer_services(db)
    customers = await service.list_customers(include_archived=include_archived)
    return CustomerListResponse(
        data=[CustomerItemResponse.model_validate(c) for c in customers]
    )


@router.get(
    "/customers/resolve-booker",
    response_model=CustomerItemResponse,
    operation_id="admin_customers_resolve_booker",
    summary="Resolve default admin booker customer",
)
async def resolve_booker(
    _: CanReadCustomers,
    db: Db,
) -> CustomerItemResponse:
    service, _ = _get_customer_services(db)
    booker = await service.resolve_booker()
    return CustomerItemResponse.model_validate(booker)


@router.get(
    "/customers/by-provider/{provider_id}",
    response_model=CustomerListResponse,
    operation_id="admin_customers_list_by_provider",
    summary="List customers who booked a specific provider",
)
async def list_customers_by_provider(
    provider_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> CustomerListResponse:
    service, _ = _get_customer_services(db)
    customers = await service.list_by_provider(provider_id)
    return CustomerListResponse(
        data=[CustomerItemResponse.model_validate(c) for c in customers]
    )


@router.post(
    "/customers",
    response_model=CustomerCreateResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_customers_create",
    summary="Create customer via admin",
)
async def create_customer(
    body: CreateCustomerRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> CustomerCreateResponse:
    service, _ = _get_customer_services(db)
    domain, temp_pwd, sms = await service.create_customer(
        first_name=body.first_name,
        last_name=body.last_name,
        phone=body.phone,
        email=body.email,
        country_code=body.country_code,
        password=body.password,
        admin_note=body.admin_note,
        ctx=ctx,
    )
    return CustomerCreateResponse(
        data=CustomerItemResponse.model_validate(domain),
        temporary_password=temp_pwd,
        sms=CustomerSmsResult.model_validate(sms),
    )


@router.post(
    "/customers/bulk-leads",
    operation_id="admin_customers_bulk_leads",
    summary="Create lead customers without auth accounts",
)
async def create_bulk_leads(
    body: BulkLeadsRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> dict[str, Any]:
    service, _ = _get_customer_services(db)
    leads = [
        {
            "first_name": item.first_name,
            "last_name": item.last_name,
            "phone": item.phone,
            "signup_source": item.signup_source,
            "address": item.address,
            "admin_note": item.admin_note,
        }
        for item in body.leads
    ]
    return await service.create_bulk_leads(leads, ctx=ctx)


@router.post(
    "/customers/{customer_id}/register",
    operation_id="admin_customers_register_lead",
    summary="Promote lead customer to registered auth account",
)
async def register_customer(
    customer_id: UUID,
    body: RegisterCustomerRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> dict[str, Any]:
    service, _ = _get_customer_services(db)
    return await service.register_lead(customer_id, password=body.password, ctx=ctx)


@router.get(
    "/customers/{customer_id}",
    response_model=CustomerDetailResponse,
    operation_id="admin_customers_get_by_id",
    summary="Get customer profile and stats",
)
async def get_customer(
    customer_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> CustomerDetailResponse:
    service, _ = _get_customer_services(db)
    customer, stats = await service.get_customer(customer_id)
    return CustomerDetailResponse(
        data=CustomerItemResponse.model_validate(customer),
        stats=CustomerStatsResponse.model_validate(stats),
    )


@router.patch(
    "/customers/{customer_id}",
    response_model=CustomerItemResponse,
    operation_id="admin_customers_archive_restore",
    summary="Archive or restore customer",
)
async def archive_customer(
    customer_id: UUID,
    body: ArchiveCustomerRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> CustomerItemResponse:
    service, _ = _get_customer_services(db)
    updated = await service.archive_customer(
        customer_id=customer_id,
        action=body.action,
        ctx=ctx,
    )
    return CustomerItemResponse.model_validate(updated)


@router.patch(
    "/customers/{customer_id}/note",
    response_model=CustomerItemResponse,
    operation_id="admin_customers_update_note",
    summary="Update customer admin note",
)
async def update_customer_note(
    customer_id: UUID,
    body: UpdateCustomerNoteRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> CustomerItemResponse:
    service, _ = _get_customer_services(db)
    updated = await service.update_customer_note(
        customer_id=customer_id,
        admin_note=body.admin_note,
        ctx=ctx,
    )
    return CustomerItemResponse.model_validate(updated)


@router.delete(
    "/customers/{customer_id}",
    status_code=status.HTTP_200_OK,
    operation_id="admin_customers_delete",
    summary="Delete customer",
)
async def delete_customer(
    customer_id: UUID,
    ctx: CanWriteCustomers,
    db: Db,
) -> dict[str, bool]:
    service, _ = _get_customer_services(db)
    await service.delete_customer(customer_id, ctx=ctx)
    return {"ok": True}


@router.post(
    "/customers/{customer_id}/convert-to-provider",
    response_model=ProviderSingleResponse,
    operation_id="admin_customers_convert_to_provider",
    summary="Convert customer to provider profile",
)
async def convert_to_provider(
    customer_id: UUID,
    ctx: CanWriteCustomers,
    db: Db,
) -> ProviderSingleResponse:
    service, _ = _get_customer_services(db)
    provider = await service.convert_to_provider(customer_id, ctx=ctx)
    return ProviderSingleResponse(data=ProviderItemResponse.model_validate(provider))


@router.get(
    "/customers/{customer_id}/bookings",
    response_model=list[ProviderBookingHistoryItemResponse],
    operation_id="admin_customers_list_bookings",
    summary="List bookings made by customer",
)
async def list_customer_bookings(
    customer_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> list[ProviderBookingHistoryItemResponse]:
    service, _ = _get_customer_services(db)
    items = await service.list_customer_bookings(customer_id)
    return [ProviderBookingHistoryItemResponse.model_validate(i) for i in items]


@router.get(
    "/customers/{customer_id}/job-requests",
    response_model=CustomerJobRequestListResponse,
    operation_id="admin_customers_list_job_requests",
    summary="List job requests submitted by customer",
)
async def list_customer_job_requests(
    customer_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> CustomerJobRequestListResponse:
    service, _ = _get_customer_services(db)
    rows = await service.list_customer_job_requests(customer_id)
    return CustomerJobRequestListResponse(
        data=[CustomerJobRequestItemResponse.model_validate(r) for r in rows]
    )


@router.get(
    "/customers/{customer_id}/wallet-transactions",
    response_model=ProviderWalletHistoryResponse,
    operation_id="admin_customers_wallet_transactions",
    summary="Get wallet transaction history for customer",
)
async def get_customer_wallet_transactions(
    customer_id: UUID,
    _: CanReadFinance,
    db: Db,
) -> ProviderWalletHistoryResponse:
    _, wallet_repo = _get_customer_services(db)
    rows, stats = await wallet_repo.get_wallet_history(customer_id)
    return ProviderWalletHistoryResponse(
        data=rows,
        stats=ProviderWalletStatsResponse.model_validate(stats),
    )


# Push readiness & send
@router.get(
    "/push/customers/{customer_id}",
    response_model=PushReadinessResponse,
    operation_id="admin_customers_push_readiness",
    summary="Check customer push notification readiness",
)
async def get_push_readiness(
    customer_id: UUID,
    _: CanWritePush,
    db: Db,
) -> PushReadinessResponse:
    service, _ = _get_customer_services(db)
    res = await service.get_push_readiness(customer_id)
    return PushReadinessResponse.model_validate(res)


@router.post(
    "/push/customers/{customer_id}",
    operation_id="admin_customers_send_push",
    summary="Send push notification to single customer",
)
async def send_customer_push(
    customer_id: UUID,
    body: SendCustomerPushRequest,
    ctx: CanWritePush,
    db: Db,
) -> dict[str, Any]:
    service, _ = _get_customer_services(db)
    return await service.send_customer_push(
        customer_id=customer_id,
        title=body.title,
        body=body.body,
        route=body.route,
        ctx=ctx,
    )


# Document deliveries
@router.get(
    "/customers/{customer_id}/document-deliveries",
    response_model=DocumentDeliveryListResponse,
    operation_id="admin_customers_list_document_deliveries",
    summary="List document deliveries to customer",
)
async def list_customer_document_deliveries(
    customer_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> DocumentDeliveryListResponse:
    service, _ = _get_customer_services(db)
    deliveries = await service.list_document_deliveries(customer_id)
    return DocumentDeliveryListResponse(
        deliveries=[DocumentDeliveryItemResponse.model_validate(d) for d in deliveries]
    )


@router.post(
    "/customers/{customer_id}/document-deliveries",
    response_model=DocumentDeliverySendResponse,
    operation_id="admin_customers_send_document_delivery",
    summary="Send document delivery to customer",
)
async def send_customer_document_delivery(
    customer_id: UUID,
    body: SendDocumentDeliveryRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> DocumentDeliverySendResponse:
    service, _ = _get_customer_services(db)
    delivery, push_res = await service.send_document_delivery(
        customer_id=customer_id,
        document_id=body.document_id,
        delivery_type=body.delivery_type,
        note=body.note,
        ctx=ctx,
    )
    return DocumentDeliverySendResponse(
        delivery=DocumentDeliveryItemResponse.model_validate(delivery),
        push=ProviderPushDispatchResult.model_validate(push_res),
    )


@router.post(
    "/customers/{customer_id}/document-deliveries/{delivery_id}/approve",
    response_model=DocumentDeliveryReviewResponse,
    operation_id="admin_customers_approve_document_delivery",
    summary="Approve a signed document delivery submitted by a customer",
)
async def approve_customer_document_delivery(
    customer_id: UUID,
    delivery_id: UUID,
    ctx: CanWriteCustomers,
    db: Db,
) -> DocumentDeliveryReviewResponse:
    service, _ = _get_customer_services(db)
    delivery, push_res = await service.approve_document_delivery(
        customer_id=customer_id,
        delivery_id=delivery_id,
        ctx=ctx,
    )
    return DocumentDeliveryReviewResponse(
        delivery=DocumentDeliveryItemResponse.model_validate(delivery),
        push=ProviderPushDispatchResult.model_validate(push_res),
    )


@router.post(
    "/customers/{customer_id}/document-deliveries/{delivery_id}/reject",
    response_model=DocumentDeliveryReviewResponse,
    operation_id="admin_customers_reject_document_delivery",
    summary="Reject a signed document delivery submitted by a customer",
)
async def reject_customer_document_delivery(
    customer_id: UUID,
    delivery_id: UUID,
    body: RejectDocumentDeliveryRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> DocumentDeliveryReviewResponse:
    service, _ = _get_customer_services(db)
    delivery, push_res = await service.reject_document_delivery(
        customer_id=customer_id,
        delivery_id=delivery_id,
        rejection_reason=body.rejection_reason,
        ctx=ctx,
    )
    return DocumentDeliveryReviewResponse(
        delivery=DocumentDeliveryItemResponse.model_validate(delivery),
        push=ProviderPushDispatchResult.model_validate(push_res),
    )


# Document submission requests
@router.get(
    "/customers/{customer_id}/document-requests",
    response_model=CustomerDocumentRequestListResponse,
    operation_id="admin_customers_list_document_requests",
    summary="List document submission requests for customer",
)
async def list_customer_document_requests(
    customer_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> CustomerDocumentRequestListResponse:
    service, _ = _get_customer_services(db)
    requests = await service.list_document_requests(customer_id)
    return CustomerDocumentRequestListResponse(
        requests=[CustomerDocumentRequestItemResponse.model_validate(r) for r in requests]
    )


@router.post(
    "/customers/{customer_id}/document-requests",
    response_model=CustomerDocumentRequestSendResponse,
    operation_id="admin_customers_create_document_request",
    summary="Request customer to submit a verification document type",
)
async def create_customer_document_request(
    customer_id: UUID,
    body: CreateDocumentRequestBody,
    ctx: CanWriteCustomers,
    db: Db,
) -> CustomerDocumentRequestSendResponse:
    service, _ = _get_customer_services(db)
    req, push_res = await service.create_document_request(
        customer_id=customer_id,
        document_id=body.document_id,
        note=body.note,
        ctx=ctx,
    )
    return CustomerDocumentRequestSendResponse(
        request=CustomerDocumentRequestItemResponse.model_validate(req),
        push=ProviderPushDispatchResult.model_validate(push_res),
    )


# Customer verification documents review
@router.get(
    "/customers/{customer_id}/documents",
    response_model=CustomerVerifyDocumentListResponse,
    operation_id="admin_customers_list_documents",
    summary="List verification documents submitted by customer",
)
async def list_customer_verify_documents(
    customer_id: UUID,
    _: CanReadCustomers,
    db: Db,
) -> CustomerVerifyDocumentListResponse:
    service, _ = _get_customer_services(db)
    docs = await service.list_verify_documents(customer_id)
    return CustomerVerifyDocumentListResponse(
        data=[CustomerVerifyDocumentItemResponse.model_validate(d) for d in docs]
    )


@router.post(
    "/customer-verify-documents/{doc_id}/approve",
    response_model=CustomerVerifyDocumentSingleResponse,
    operation_id="admin_customers_approve_document",
    summary="Approve a customer verification document",
)
async def approve_customer_verify_document(
    doc_id: UUID,
    ctx: CanWriteCustomers,
    db: Db,
) -> CustomerVerifyDocumentSingleResponse:
    service, _ = _get_customer_services(db)
    updated = await service.approve_verify_document(doc_id, ctx=ctx)
    return CustomerVerifyDocumentSingleResponse(
        data=CustomerVerifyDocumentItemResponse.model_validate(updated)
    )


@router.post(
    "/customer-verify-documents/{doc_id}/reject",
    response_model=CustomerVerifyDocumentSingleResponse,
    operation_id="admin_customers_reject_document",
    summary="Reject a customer verification document",
)
async def reject_customer_verify_document(
    doc_id: UUID,
    body: RejectCustomerVerifyDocumentRequest,
    ctx: CanWriteCustomers,
    db: Db,
) -> CustomerVerifyDocumentSingleResponse:
    service, _ = _get_customer_services(db)
    updated = await service.reject_verify_document(
        doc_id=doc_id,
        rejection_reason=body.rejection_reason,
        ctx=ctx,
    )
    return CustomerVerifyDocumentSingleResponse(
        data=CustomerVerifyDocumentItemResponse.model_validate(updated)
    )

