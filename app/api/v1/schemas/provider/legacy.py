"""Non-profile/non-company provider schemas (documents, payment methods) pending sub-domain split."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.api.v1.schemas.base import MobileApiSchema


class ProviderDocumentOut(MobileApiSchema):
    id: UUID
    created_at: datetime = Field(serialization_alias="createdAt")
    provider_id: UUID = Field(serialization_alias="providerId")
    provider_name: str | None = Field(default=None, serialization_alias="providerName")
    provider_email: str | None = Field(default=None, serialization_alias="providerEmail")
    document_id: UUID | None = Field(default=None, serialization_alias="documentId")
    document_image: str | None = Field(default=None, serialization_alias="documentImage")
    is_verify: bool | None = Field(default=None, serialization_alias="isVerify")


class ProviderDocumentWrite(MobileApiSchema):
    document_id: UUID = Field(alias="documentId")
    document_image: str = Field(alias="documentImage")


class ProviderDocumentsBody(MobileApiSchema):
    documents: list[ProviderDocumentWrite]
    provider_name: str | None = Field(default=None, alias="providerName")
    provider_email: str | None = Field(default=None, alias="providerEmail")


class PaymentMethodOut(MobileApiSchema):
    id: UUID
    provider_id: UUID | None = Field(default=None, serialization_alias="providerID")
    method_type: str | None = None
    method_code: str | None = None
    method_name: str | None = None
    holder_name: str | None = Field(default=None, serialization_alias="holderName")
    account_number: str | None = Field(default=None, serialization_alias="accountNumber")
    swift_code: str | None = Field(default=None, serialization_alias="swiftCode")
    bank_name: str | None = Field(default=None, serialization_alias="bankName")
    branch_city: str | None = Field(default=None, serialization_alias="branchCity")
    branch_country: str | None = Field(default=None, serialization_alias="branchCountry")
    is_active: bool | None = None
    is_default: bool | None = None
    currency: str | None = None


class PaymentMethodWrite(MobileApiSchema):
    method_type: str | None = None
    method_code: str | None = None
    method_name: str | None = None
    holder_name: str | None = Field(default=None, alias="holderName")
    account_number: str | None = Field(default=None, alias="accountNumber")
    swift_code: str | None = Field(default=None, alias="swiftCode")
    bank_name: str | None = Field(default=None, alias="bankName")
    branch_city: str | None = Field(default=None, alias="branchCity")
    branch_country: str | None = Field(default=None, alias="branchCountry")
    is_active: bool | None = None
    is_default: bool | None = None
    currency: str | None = None
