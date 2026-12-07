"""Normalize booked_service table: drop redundant columns, add FKs, and rename to snake_case.

Revision ID: 0018_normalize_booked_service
Revises: 0017_normalize_service_table
Create Date: 2026-12-07 11:20:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018_normalize_booked_service"
down_revision: Union[str, Sequence[str], None] = "0017_normalize_service_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Drop redundant reference and customer snapshot columns
    op.drop_column("booked_service", "payment_id")
    op.drop_column("booked_service", "provider_user_id")
    op.drop_column("booked_service", "customer_user_id")
    op.drop_column("booked_service", "firstName")
    op.drop_column("booked_service", "lastName")
    op.drop_column("booked_service", "email")
    op.drop_column("booked_service", "phoneNumber")
    op.drop_column("booked_service", "countryCode")

    # 2. Rename camelCase columns to snake_case
    op.alter_column("booked_service", "serviceName", new_column_name="service_name")
    op.alter_column("booked_service", "totalAmount", new_column_name="total_amount")
    op.alter_column("booked_service", "subTotal", new_column_name="sub_total")
    op.alter_column("booked_service", "taxList", new_column_name="tax_list")
    op.alter_column("booked_service", "bookingDate", new_column_name="booking_date")
    op.alter_column("booked_service", "paymentCompleted", new_column_name="payment_completed")
    op.alter_column(
        "booked_service",
        "prePaymentExtraChargePayment",
        new_column_name="pre_payment_extra_charge_payment",
    )
    op.alter_column("booked_service", "postJobPayment", new_column_name="post_job_payment")
    op.alter_column("booked_service", "providerMySelf", new_column_name="provider_myself")
    op.alter_column("booked_service", "serviceImage", new_column_name="service_image")
    op.alter_column("booked_service", "createdAt", new_column_name="created_at")
    op.alter_column("booked_service", "bookingAddress", new_column_name="booking_address")
    op.alter_column("booked_service", "serviceDetails", new_column_name="service_details")
    op.alter_column("booked_service", "paymentType", new_column_name="payment_type")
    op.alter_column("booked_service", "currentPeriodStart", new_column_name="current_period_start")
    op.alter_column("booked_service", "currentPeriodEnd", new_column_name="current_period_end")
    op.alter_column("booked_service", "nextCycleDue", new_column_name="next_cycle_due")
    op.alter_column("booked_service", "adminCommission", new_column_name="admin_commission")
    op.alter_column("booked_service", "startTime", new_column_name="start_time")
    op.alter_column("booked_service", "endTime", new_column_name="end_time")
    op.alter_column("booked_service", "holdTime", new_column_name="hold_time")
    op.alter_column("booked_service", "extraChargeAmount", new_column_name="extra_charge_amount")
    op.alter_column("booked_service", "extraChargeGst", new_column_name="extra_charge_gst")
    op.alter_column("booked_service", "extraChargeModel", new_column_name="extra_charge_model")
    op.alter_column("booked_service", "postJob", new_column_name="post_job")
    op.alter_column("booked_service", "nextCycleNotifiedAt", new_column_name="next_cycle_notified_at")

    # 3. Add foreign keys
    op.create_foreign_key("fk_booked_service_provider_id", "booked_service", "provider", ["provider_id"], ["id"])
    op.create_foreign_key("fk_booked_service_customer_id", "booked_service", "customer", ["customer_id"], ["id"])
    op.create_foreign_key("fk_booked_service_service_id", "booked_service", "service", ["service_id"], ["id"])
    op.create_foreign_key("fk_booked_service_handyman_id", "booked_service", "handyman", ["handyman_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_booked_service_handyman_id", "booked_service", type_="foreignkey")
    op.drop_constraint("fk_booked_service_service_id", "booked_service", type_="foreignkey")
    op.drop_constraint("fk_booked_service_customer_id", "booked_service", type_="foreignkey")
    op.drop_constraint("fk_booked_service_provider_id", "booked_service", type_="foreignkey")

    op.alter_column("booked_service", "next_cycle_notified_at", new_column_name="nextCycleNotifiedAt")
    op.alter_column("booked_service", "post_job", new_column_name="postJob")
    op.alter_column("booked_service", "extra_charge_model", new_column_name="extraChargeModel")
    op.alter_column("booked_service", "extra_charge_gst", new_column_name="extraChargeGst")
    op.alter_column("booked_service", "extra_charge_amount", new_column_name="extraChargeAmount")
    op.alter_column("booked_service", "hold_time", new_column_name="holdTime")
    op.alter_column("booked_service", "end_time", new_column_name="endTime")
    op.alter_column("booked_service", "start_time", new_column_name="startTime")
    op.alter_column("booked_service", "admin_commission", new_column_name="adminCommission")
    op.alter_column("booked_service", "next_cycle_due", new_column_name="nextCycleDue")
    op.alter_column("booked_service", "current_period_end", new_column_name="currentPeriodEnd")
    op.alter_column("booked_service", "current_period_start", new_column_name="currentPeriodStart")
    op.alter_column("booked_service", "payment_type", new_column_name="paymentType")
    op.alter_column("booked_service", "service_details", new_column_name="serviceDetails")
    op.alter_column("booked_service", "booking_address", new_column_name="bookingAddress")
    op.alter_column("booked_service", "created_at", new_column_name="createdAt")
    op.alter_column("booked_service", "service_image", new_column_name="serviceImage")
    op.alter_column("booked_service", "provider_myself", new_column_name="providerMySelf")
    op.alter_column("booked_service", "post_job_payment", new_column_name="postJobPayment")
    op.alter_column(
        "booked_service",
        "pre_payment_extra_charge_payment",
        new_column_name="prePaymentExtraChargePayment",
    )
    op.alter_column("booked_service", "payment_completed", new_column_name="paymentCompleted")
    op.alter_column("booked_service", "booking_date", new_column_name="bookingDate")
    op.alter_column("booked_service", "tax_list", new_column_name="taxList")
    op.alter_column("booked_service", "sub_total", new_column_name="subTotal")
    op.alter_column("booked_service", "total_amount", new_column_name="totalAmount")
    op.alter_column("booked_service", "service_name", new_column_name="serviceName")

    op.add_column("booked_service", sa.Column("countryCode", sa.Text(), nullable=True))
    op.add_column("booked_service", sa.Column("phoneNumber", sa.Text(), nullable=False, server_default=""))
    op.add_column("booked_service", sa.Column("email", sa.Text(), nullable=True))
    op.add_column("booked_service", sa.Column("lastName", sa.Text(), nullable=False, server_default=""))
    op.add_column("booked_service", sa.Column("firstName", sa.Text(), nullable=False, server_default=""))
    op.add_column("booked_service", sa.Column("customer_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("booked_service", sa.Column("provider_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("booked_service", sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=True))
