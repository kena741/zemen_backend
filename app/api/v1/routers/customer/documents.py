"""Customer verification document, delivery, and submission request endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.customer.deps import get_customer_document_service
from app.api.v1.schemas.customer.documents import (
    CustomerDeliveryOut,
    CustomerDocumentOut,
    CustomerDocumentRequestOut,
    CustomerDocumentsBody,
    SignedDeliveryUploadBody,
)
from app.core.security.deps import RequireCustomer
from app.core.services.customer import CustomerDocumentService

router = APIRouter(prefix="/customers", tags=["Customer Documents"])


@router.get(
    "/me/documents",
    response_model=list[CustomerDocumentOut],
    operation_id="customers_list_documents",
    summary="List verification documents submitted by the customer",
)
async def list_my_documents(
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
) -> list[CustomerDocumentOut]:
    assert ctx.customer_id is not None
    rows = await service.list_customer_documents(ctx.customer_id)
    return [CustomerDocumentOut.model_validate(r) for r in rows]


@router.put(
    "/me/documents",
    response_model=list[CustomerDocumentOut],
    operation_id="customers_submit_documents",
    summary="Submit or replace verification documents",
)
async def submit_my_documents(
    body: CustomerDocumentsBody,
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
) -> list[CustomerDocumentOut]:
    assert ctx.customer_id is not None
    rows = await service.submit_documents(
        customer_id=ctx.customer_id,
        documents=[(doc.document_id, doc.document_image) for doc in body.documents],
        customer_name=body.customer_name,
        customer_email=body.customer_email,
    )
    return [CustomerDocumentOut.model_validate(r) for r in rows]


@router.delete(
    "/me/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="customers_delete_document",
    summary="Delete a single verification document",
)
async def delete_my_document(
    document_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
) -> None:
    assert ctx.customer_id is not None
    await service.delete_document(ctx.customer_id, document_id)


@router.get(
    "/me/document-deliveries",
    response_model=list[CustomerDeliveryOut],
    operation_id="customers_list_document_deliveries",
    summary="List documents shared by admin (digital keep and agreements)",
)
async def list_my_document_deliveries(
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
) -> list[CustomerDeliveryOut]:
    assert ctx.customer_id is not None
    rows = await service.list_deliveries(ctx.customer_id)
    return [CustomerDeliveryOut.model_validate(r) for r in rows]


@router.post(
    "/me/document-deliveries/{delivery_id}/acknowledge",
    response_model=CustomerDeliveryOut,
    operation_id="customers_acknowledge_document_delivery",
    summary="Acknowledge receipt of a shared document",
)
async def acknowledge_document_delivery(
    delivery_id: UUID,
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
) -> CustomerDeliveryOut:
    assert ctx.customer_id is not None
    delivery = await service.acknowledge_delivery(ctx.customer_id, delivery_id)
    return CustomerDeliveryOut.model_validate(delivery)


@router.post(
    "/me/document-deliveries/{delivery_id}/upload-signed",
    response_model=CustomerDeliveryOut,
    operation_id="customers_upload_signed_document_delivery",
    summary="Upload signed version of a signature-required document delivery",
)
async def upload_signed_document_delivery(
    delivery_id: UUID,
    body: SignedDeliveryUploadBody,
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
) -> CustomerDeliveryOut:
    assert ctx.customer_id is not None
    delivery = await service.upload_signed_delivery(
        customer_id=ctx.customer_id,
        delivery_id=delivery_id,
        signed_document_url=body.signed_document_url,
    )
    return CustomerDeliveryOut.model_validate(delivery)


@router.get(
    "/me/document-requests",
    response_model=list[CustomerDocumentRequestOut],
    operation_id="customers_list_document_requests",
    summary="List admin document submission requests for the authenticated customer",
)
async def list_my_document_requests(
    ctx: RequireCustomer,
    service: Annotated[CustomerDocumentService, Depends(get_customer_document_service)],
    request_status: str | None = Query(default="pending", alias="status"),
) -> list[CustomerDocumentRequestOut]:
    assert ctx.customer_id is not None
    rows = await service.list_document_requests(ctx.customer_id, status=request_status)
    return [CustomerDocumentRequestOut.model_validate(r) for r in rows]
