"""Customer verification document, delivery, and submission request schemas."""

from __future__ import annotations

from datetime import datetime
from urllib.parse import urlparse
from uuid import UUID

from pydantic import field_validator

from app.api.v1.schemas.base import MobileApiSchema


def _validate_http_url(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http(s) URL.")
    return cleaned


class CustomerDocumentOut(MobileApiSchema):
    id: UUID
    created_at: datetime
    updated_at: datetime | None = None
    customer_id: UUID
    customer_name: str | None = None
    customer_email: str | None = None
    document_id: UUID | None = None
    document_image: str | None = None
    is_verify: bool | None = None
    rejection_reason: str | None = None
    document_name: str | None = None


class CustomerDocumentWrite(MobileApiSchema):
    document_id: UUID
    document_image: str

    @field_validator("document_image")
    @classmethod
    def _validate_document_image(cls, value: str) -> str:
        return _validate_http_url(value, "documentImage")


class CustomerDocumentsBody(MobileApiSchema):
    documents: list[CustomerDocumentWrite]
    customer_name: str | None = None
    customer_email: str | None = None

    @field_validator("documents")
    @classmethod
    def _validate_documents_non_empty(
        cls, value: list[CustomerDocumentWrite]
    ) -> list[CustomerDocumentWrite]:
        if not value:
            raise ValueError("documents must contain at least one item.")
        return value


class CustomerDeliveryOut(MobileApiSchema):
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
        return _validate_http_url(value, "signedDocumentUrl")


class CustomerDocumentRequestOut(MobileApiSchema):
    id: UUID
    customer_id: UUID
    document_id: UUID
    note: str | None = None
    status: str
    verify_document_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    document_name: str | None = None
    document_description: str | None = None
