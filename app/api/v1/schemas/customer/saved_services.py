"""Customer saved service detail draft schemas."""

from __future__ import annotations

from uuid import UUID

from pydantic import Field

from app.api.v1.schemas.common import APIModel


class SavedServiceDetailOut(APIModel):
    id: UUID
    service_name: str | None = Field(default=None, serialization_alias="serviceName")
    description: str | None = None
    price: float | None = None
    service_image: list[str] = Field(default_factory=list, serialization_alias="serviceImage")
    category_id: str | None = Field(default=None, serialization_alias="categoryId")
    sub_category_id: str | None = Field(default=None, serialization_alias="subCategoryId")
    category_model: dict | None = Field(default=None, serialization_alias="categoryModel")
    sub_category_model: dict | None = Field(default=None, serialization_alias="subCategoryModel")


class SavedServiceDetailWrite(APIModel):
    id: UUID | None = None
    service_name: str | None = Field(default=None, alias="serviceName")
    description: str | None = None
    price: float | None = None
    service_image: list[str] | None = Field(default=None, alias="serviceImage")
    category_id: str | None = Field(default=None, alias="categoryId")
    sub_category_id: str | None = Field(default=None, alias="subCategoryId")
    category_model: dict | None = Field(default=None, alias="categoryModel")
    sub_category_model: dict | None = Field(default=None, alias="subCategoryModel")


class SavedServicesOut(APIModel):
    customer_id: UUID = Field(serialization_alias="customerId")
    service_details_list: list[SavedServiceDetailOut] = Field(
        default_factory=list, serialization_alias="serviceDetailsList"
    )


class SavedServicesWrite(APIModel):
    service_details_list: list[SavedServiceDetailWrite] = Field(
        default_factory=list, alias="serviceDetailsList"
    )
