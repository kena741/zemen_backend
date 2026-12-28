"""Add customer_verify_documents and customer_document_requests tables.

Revision ID: 0024_customer_documents
Revises: 0023_add_coupon_timestamps
Create Date: 2026-12-28 09:50:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_customer_documents"
down_revision: Union[str, Sequence[str], None] = "0023_add_coupon_timestamps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customer_verify_documents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("customer_name", sa.Text(), nullable=True),
        sa.Column("customer_email", sa.Text(), nullable=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_image", sa.Text(), nullable=False),
        sa.Column("is_verify", sa.Boolean(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        op.f("ix_customer_verify_documents_customer_id"),
        "customer_verify_documents",
        ["customer_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_customer_verify_documents_document_id"),
        "customer_verify_documents",
        ["document_id"],
        unique=False,
    )

    op.create_table(
        "customer_document_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "customer_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("verify_document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        op.f("ix_customer_document_requests_customer_id"),
        "customer_document_requests",
        ["customer_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_customer_document_requests_document_id"),
        "customer_document_requests",
        ["document_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_customer_document_requests_document_id"),
        table_name="customer_document_requests",
    )
    op.drop_index(
        op.f("ix_customer_document_requests_customer_id"),
        table_name="customer_document_requests",
    )
    op.drop_table("customer_document_requests")

    op.drop_index(
        op.f("ix_customer_verify_documents_document_id"),
        table_name="customer_verify_documents",
    )
    op.drop_index(
        op.f("ix_customer_verify_documents_customer_id"),
        table_name="customer_verify_documents",
    )
    op.drop_table("customer_verify_documents")
