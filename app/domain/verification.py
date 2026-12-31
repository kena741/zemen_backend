"""Domain models for verify documents, admin document deliveries, and document requests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass
class VerifyDocumentDomain:
    id: UUID
    provider_id: UUID
    created_at: datetime
    provider_name: str | None = None
    provider_email: str | None = None
    document_id: UUID | None = None
    document_image: str | None = None
    is_verify: bool | None = None
    document_name: str | None = None
    sub_category_name: str | None = None


@dataclass
class DocumentDeliveryDomain:
    id: UUID
    document_id: UUID
    recipient_type: str
    recipient_id: UUID
    sent_by: UUID | None
    sent_at: datetime
    delivery_type: str = "keep_digital"
    status: str = "sent"
    note: str | None = None
    signed_document_url: str | None = None
    rejection_reason: str | None = None
    acknowledged_at: datetime | None = None
    responded_at: datetime | None = None
    document_title: str | None = None
    document_category: str | None = None
    file_name: str | None = None
    storage_path: str | None = None


@dataclass
class ProviderDocumentRequestDomain:
    id: UUID
    provider_id: UUID
    document_id: UUID
    requested_by: UUID | None = None
    note: str | None = None
    status: str = "pending"
    verify_document_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    document_name: str | None = None
    document_description: str | None = None


@dataclass
class CustomerVerifyDocumentDomain:
    id: UUID
    customer_id: UUID
    created_at: datetime
    updated_at: datetime | None = None
    customer_name: str | None = None
    customer_email: str | None = None
    document_id: UUID | None = None
    document_image: str | None = None
    is_verify: bool | None = None
    rejection_reason: str | None = None
    document_name: str | None = None


@dataclass
class CustomerDocumentRequestDomain:
    id: UUID
    customer_id: UUID
    document_id: UUID
    requested_by: UUID | None = None
    note: str | None = None
    status: str = "pending"
    verify_document_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    document_name: str | None = None
    document_description: str | None = None
