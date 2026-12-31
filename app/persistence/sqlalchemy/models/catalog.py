from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, Numeric, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.persistence.sqlalchemy.base import Base
from app.persistence.sqlalchemy.enums import FEATURE_REQUEST_STATUS


class Category(Base):
    __tablename__ = "category"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    category_name: Mapped[str] = mapped_column("categoryName", Text, nullable=False)
    image: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class SubCategory(Base):
    __tablename__ = "sub_category"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    sub_category_name: Mapped[str] = mapped_column("subCategoryName", Text, nullable=False)
    category_id: Mapped[UUID] = mapped_column("categoryId", Uuid(as_uuid=True), nullable=False, index=True)
    is_free: Mapped[bool] = mapped_column("isFree", Boolean, nullable=False, default=False)


class Service(Base):
    __tablename__ = "service"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    provider_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("provider.id"), nullable=False, index=True
    )
    service_name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("category.id"), nullable=False
    )
    sub_category_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sub_category.id"), nullable=False
    )
    type: Mapped[str] = mapped_column(Text, nullable=False, default="fixed")
    service_location_mode: Mapped[str] = mapped_column(Text, nullable=False, default="onsite")
    price: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    discount: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    pre_payment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    feature: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    slug: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_image: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_sum: Mapped[Decimal] = mapped_column(Numeric, nullable=False, default=Decimal("0"))
    location: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    duration: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allows_custom_offer: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pricing_type: Mapped[str] = mapped_column(Text, nullable=False, default="ONE_TIME")
    billing_interval: Mapped[str | None] = mapped_column(Text, nullable=True)
    billing_interval_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pre_payment_percent: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    video: Mapped[str | None] = mapped_column(Text, nullable=True)
    feature_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    feature_requested_status: Mapped[str | None] = mapped_column(
        FEATURE_REQUEST_STATUS,
        nullable=True,
        default="none",
    )


class ServiceLike(Base):
    __tablename__ = "service_likes"

    service_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("service.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CustomersService(Base):
    __tablename__ = "customers_service"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    customer_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("customer.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CustomerServiceDetail(Base):
    __tablename__ = "customer_service_details"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    customer_service_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("customers_service.id", ondelete="CASCADE"), nullable=True, index=True
    )
    service_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    service_images: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    category_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    category_image: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_model_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    sub_category_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    sub_category_model: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column("create_at", DateTime(timezone=True), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    discount: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration: Mapped[str | None] = mapped_column(Text, nullable=True)
    feature: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    liked_user: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    location_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    position_geohash: Mapped[str | None] = mapped_column(Text, nullable=True)
    position_geopoint: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    pre_payment: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    provider_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_count: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_sum: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    type: Mapped[str | None] = mapped_column(Text, nullable=True)
