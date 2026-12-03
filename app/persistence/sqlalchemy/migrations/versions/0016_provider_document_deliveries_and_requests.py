"""Extend document_deliveries and add provider_document_requests table.

Revision ID: 0016_provider_doc_workflows
Revises: 0015_users_role_uniqueness
Create Date: 2026-12-03 10:45:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016_provider_doc_workflows"
down_revision: Union[str, Sequence[str], None] = "0015_users_role_uniqueness"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "document_deliveries",
        sa.Column("delivery_type", sa.Text(), nullable=False, server_default="keep_digital"),
    )
    op.add_column(
        "document_deliveries",
        sa.Column("status", sa.Text(), nullable=False, server_default="sent"),
    )
    op.add_column(
        "document_deliveries",
        sa.Column("note", sa.Text(), nullable=True),
    )
    op.add_column(
        "document_deliveries",
        sa.Column("signed_document_url", sa.Text(), nullable=True),
    )
    op.add_column(
        "document_deliveries",
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "document_deliveries",
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_column("document_deliveries", "channel")
    op.drop_column("document_deliveries", "delivery_metadata")

    op.create_table(
        "provider_document_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("verify_document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        op.f("ix_provider_document_requests_provider_id"),
        "provider_document_requests",
        ["provider_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_provider_document_requests_document_id"),
        "provider_document_requests",
        ["document_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_provider_document_requests_document_id"),
        table_name="provider_document_requests",
    )
    op.drop_index(
        op.f("ix_provider_document_requests_provider_id"),
        table_name="provider_document_requests",
    )
    op.drop_table("provider_document_requests")
    op.add_column(
        "document_deliveries",
        sa.Column("delivery_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "document_deliveries",
        sa.Column("channel", sa.Text(), nullable=True),
    )
    op.drop_column("document_deliveries", "responded_at")
    op.drop_column("document_deliveries", "acknowledged_at")
    op.drop_column("document_deliveries", "signed_document_url")
    op.drop_column("document_deliveries", "note")
    op.drop_column("document_deliveries", "status")
    op.drop_column("document_deliveries", "delivery_type")
