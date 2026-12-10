"""Core service for customer-saved service detail drafts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.domain.exceptions import EntityNotFoundError
from app.persistence.repositories.saved_services_repo import SavedServicesRepository
from app.persistence.sqlalchemy.models.catalog import CustomerServiceDetail


def _build_detail_payload(item: dict[str, Any], parent_id: UUID) -> dict[str, Any]:
    category = item.get("category_model") if isinstance(item.get("category_model"), dict) else {}
    return {
        "id": item.get("id") or uuid4(),
        "customer_service_id": parent_id,
        "service_name": item.get("service_name"),
        "description": item.get("description"),
        "price": float(item["price"]) if item.get("price") is not None else None,
        "service_images": item.get("service_image") or item.get("service_images") or [],
        "category_id": item.get("category_id") or category.get("id"),
        "category_name": category.get("categoryName") or category.get("category_name"),
        "category_image": category.get("image"),
        "category_active": category.get("active"),
        "category_model_id": item.get("category_id") or category.get("id"),
        "sub_category_id": item.get("sub_category_id"),
        "sub_category_model": item.get("sub_category_model"),
        "created_at": datetime.now(UTC),
    }


def serialize_saved_detail(row: CustomerServiceDetail) -> dict[str, Any]:
    """Convert a CustomerServiceDetail ORM row into the SavedServiceDetailOut shape."""
    return {
        "id": row.id,
        "service_name": row.service_name,
        "description": row.description,
        "price": row.price,
        "service_image": row.service_images or [],
        "category_id": row.category_id,
        "sub_category_id": row.sub_category_id,
        "category_model": {
            "id": row.category_model_id or row.category_id,
            "categoryName": row.category_name,
            "image": row.category_image,
            "active": row.category_active,
        },
        "sub_category_model": row.sub_category_model,
    }


class CustomerSavedServicesService:
    """Service managing a customer's saved service drafts."""

    def __init__(self, saved_repo: SavedServicesRepository) -> None:
        self.saved_repo = saved_repo

    async def list_for_customer(self, customer_id: UUID) -> list[dict[str, Any]]:
        parent = await self.saved_repo.get_container(customer_id)
        if parent is None:
            return []
        rows = await self.saved_repo.list_details(parent.id)
        return [serialize_saved_detail(r) for r in rows]

    async def replace_for_customer(
        self, customer_id: UUID, items: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        parent = await self.saved_repo.ensure_container(customer_id)
        payloads = [_build_detail_payload(item, parent.id) for item in items]
        rows = await self.saved_repo.replace_details(parent.id, payloads)
        return [serialize_saved_detail(r) for r in rows]

    async def delete_detail(self, customer_id: UUID, detail_id: UUID) -> None:
        parent = await self.saved_repo.get_container(customer_id)
        if parent is None:
            raise EntityNotFoundError("Service detail", detail_id)
        deleted = await self.saved_repo.delete_detail(parent.id, detail_id)
        if not deleted:
            raise EntityNotFoundError("Service detail", detail_id)
