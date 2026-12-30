"""Provider verification document, delivery, and submission request schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import field_validator

from app.api.v1.schemas.base import MobileApiSchema


class ProviderDocumentOut(MobileApiSchema):
    id: UUID
    created_at: datetime
    provider_id: UUID
    provider_name: str | None = None
    provider_email: str | None = None
    document_id: UUID | None = None
    document_image: str | None = None
    is_verify: bool | None = None


class ProviderDocumentWrite(MobileApiSchema):
    document_id: UUID
    document_image: str

    @field_validator("document_image")
    @classmethod
    def _validate_document_image(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("documentImage must not be empty.")
        return cleaned


class ProviderDocumentsBody(MobileApiSchema):
    documents: list[ProviderDocumentWrite]
    provider_name: str | None = None
    provider_email: str | None = None


class ProviderDeliveryOut(MobileApiSchema):
    id: UUID
    document_id: UUID
    delivery_type: str
    status: str
    note: str | None = None
    signed_document_url: str | None = None
    rejection_reason: str | None = None
    sent_at: datetime
    acknowledged_at: datetime | None = None
    responded_at: datetime | None = None
    document_title: str | None = None
    document_category: str | None = None
    file_name: str | None = None
    storage_path: str | None = None


class SignedDeliveryUploadBody(MobileApiSchema):
    signed_document_url: str

    @field_validator("signed_document_url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("signedDocumentUrl must not be empty.")
        return cleaned


class ProviderDocumentRequestOut(MobileApiSchema):
    id: UUID
    provider_id: UUID
    document_id: UUID
    note: str | None = None
    status: str
    verify_document_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    document_name: str | None = None
    document_description: str | None = None
