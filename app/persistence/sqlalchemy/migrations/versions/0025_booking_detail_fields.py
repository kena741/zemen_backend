"""Add admin booking detail fields, clearance metadata, and booking documents.

Revision ID: 0025_booking_detail_fields
Revises: 0024_customer_documents
Create Date: 2026-12-30 09:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0025_booking_detail_fields"
down_revision: Union[str, Sequence[str], None] = "0025_document_delivery_review"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "booked_service",
        sa.Column("clearance_meta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("booked_service", sa.Column("hire_stage", sa.Text(), nullable=True))
    op.add_column(
        "booked_service",
        sa.Column("testing_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "booked_service",
        sa.Column("testing_ends_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("booked_service", sa.Column("hire_cancelled_from", sa.Text(), nullable=True))
    op.add_column("booked_service", sa.Column("needs_discussion", sa.Boolean(), nullable=True))

    op.create_table(
        "booked_service_document",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("booked_service.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("doc_type", sa.Text(), nullable=False),
        sa.Column("storage_url", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        op.f("ix_booked_service_document_booking_id"),
        "booked_service_document",
        ["booking_id"],
        unique=False,
    )
    op.create_index(
        "uq_booked_service_document_booking_type",
        "booked_service_document",
        ["booking_id", "doc_type"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_booked_service_document_booking_type", table_name="booked_service_document")
    op.drop_index(
        op.f("ix_booked_service_document_booking_id"), table_name="booked_service_document"
    )
    op.drop_table("booked_service_document")

    op.drop_column("booked_service", "needs_discussion")
    op.drop_column("booked_service", "hire_cancelled_from")
    op.drop_column("booked_service", "testing_ends_at")
    op.drop_column("booked_service", "testing_started_at")
    op.drop_column("booked_service", "hire_stage")
    op.drop_column("booked_service", "clearance_meta")
