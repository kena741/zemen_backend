"""Provider verification document, delivery, and submission request endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.routers.provider.deps import get_provider_document_service
from app.api.v1.schemas.provider.documents import (
    ProviderDeliveryOut,
    ProviderDocumentOut,
    ProviderDocumentRequestOut,
    ProviderDocumentsBody,
    SignedDeliveryUploadBody,
)
from app.core.security.deps import RequireProvider
from app.core.services.provider import ProviderDocumentService

router = APIRouter(prefix="/providers", tags=["Provider Documents"])


@router.get(
    "/me/documents",
    response_model=list[ProviderDocumentOut],
    operation_id="providers_list_documents",
    summary="List verification documents submitted by the provider",
)
async def list_my_documents(
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
) -> list[ProviderDocumentOut]:
    assert ctx.provider_id is not None
    rows = await service.list_provider_documents(ctx.provider_id)
    return [ProviderDocumentOut.model_validate(r) for r in rows]


@router.put(
    "/me/documents",
    response_model=list[ProviderDocumentOut],
    operation_id="providers_submit_documents",
    summary="Submit or replace verification documents",
)
async def submit_my_documents(
    body: ProviderDocumentsBody,
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
) -> list[ProviderDocumentOut]:
    assert ctx.provider_id is not None
    rows = await service.submit_documents(
        provider_id=ctx.provider_id,
        documents=[(doc.document_id, doc.document_image) for doc in body.documents],
        provider_name=body.provider_name,
        provider_email=body.provider_email,
    )
    return [ProviderDocumentOut.model_validate(r) for r in rows]


@router.delete(
    "/me/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="providers_delete_document",
    summary="Delete a single verification document",
)
async def delete_my_document(
    document_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
) -> None:
    assert ctx.provider_id is not None
    await service.delete_document(ctx.provider_id, document_id)


@router.get(
    "/me/document-deliveries",
    response_model=list[ProviderDeliveryOut],
    operation_id="providers_list_document_deliveries",
    summary="List documents shared by admin (digital keep and agreements)",
)
async def list_my_document_deliveries(
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
) -> list[ProviderDeliveryOut]:
    assert ctx.provider_id is not None
    rows = await service.list_deliveries(ctx.provider_id)
    return [ProviderDeliveryOut.model_validate(r) for r in rows]


@router.post(
    "/me/document-deliveries/{delivery_id}/acknowledge",
    response_model=ProviderDeliveryOut,
    operation_id="providers_acknowledge_document_delivery",
    summary="Acknowledge receipt of a shared document",
)
async def acknowledge_document_delivery(
    delivery_id: UUID,
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
) -> ProviderDeliveryOut:
    assert ctx.provider_id is not None
    delivery = await service.acknowledge_delivery(ctx.provider_id, delivery_id)
    return ProviderDeliveryOut.model_validate(delivery)


@router.post(
    "/me/document-deliveries/{delivery_id}/upload-signed",
    response_model=ProviderDeliveryOut,
    operation_id="providers_upload_signed_document_delivery",
    summary="Upload signed version of a signature-required document delivery",
)
async def upload_signed_document_delivery(
    delivery_id: UUID,
    body: SignedDeliveryUploadBody,
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
) -> ProviderDeliveryOut:
    assert ctx.provider_id is not None
    delivery = await service.upload_signed_delivery(
        provider_id=ctx.provider_id,
        delivery_id=delivery_id,
        signed_document_url=body.signed_document_url,
    )
    return ProviderDeliveryOut.model_validate(delivery)


@router.get(
    "/me/document-requests",
    response_model=list[ProviderDocumentRequestOut],
    operation_id="providers_list_document_requests",
    summary="List admin document submission requests for the authenticated provider",
)
async def list_my_document_requests(
    ctx: RequireProvider,
    service: Annotated[ProviderDocumentService, Depends(get_provider_document_service)],
    request_status: str | None = Query(default="pending", alias="status"),
) -> list[ProviderDocumentRequestOut]:
    assert ctx.provider_id is not None
    rows = await service.list_document_requests(ctx.provider_id, status=request_status)
    return [ProviderDocumentRequestOut.model_validate(r) for r in rows]
