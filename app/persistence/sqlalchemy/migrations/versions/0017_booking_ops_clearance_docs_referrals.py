"""Booking clearance, cycle reminders, docs, provider referrals.

Revision ID: 0017_booking_ops_gaps
Revises: 0016_provider_doc_workflows
Create Date: 2026-12-09 12:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_booking_ops_gaps"
down_revision: Union[str, Sequence[str], None] = "0016_provider_doc_workflows"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "booked_service",
        sa.Column("clearanceMeta", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "booked_service",
        sa.Column("cycleReminderLog", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )

    op.create_table(
        "booking_document",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("doc_type", sa.Text(), nullable=False),
        sa.Column("storage_url", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=True),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["booking_id"], ["booked_service.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("booking_id", "doc_type", name="uq_booking_document_booking_doc_type"),
        sa.CheckConstraint(
            "doc_type IN ("
            "'health','fdre_police','guarantor_teyaz','both_side_agreement','payment_policy'"
            ")",
            name="ck_booking_document_doc_type",
        ),
    )
    op.create_index(
        "ix_booking_document_booking_id",
        "booking_document",
        ["booking_id"],
        unique=False,
    )

    op.add_column(
        "provider",
        sa.Column("referred_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_provider_referred_by",
        "provider",
        "provider",
        ["referred_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "provider_referred_by_idx",
        "provider",
        ["referred_by"],
        unique=False,
        postgresql_where=sa.text("referred_by IS NOT NULL"),
    )

    op.execute(
        sa.text(
            """
            INSERT INTO app_settings (id, data, updated_at)
            VALUES (
              'commission_tiers',
              '{
                "currency":"ETB",
                "ereftCompanyMatch":"ereft",
                "recurring":{"under":20000,"feeUnder":1000,"feeAtOrAbove":2000},
                "firstMonthAgreementPercent":{"ereft":30,"other":15}
              }'::jsonb,
              now()
            )
            ON CONFLICT (id) DO UPDATE
            SET data = EXCLUDED.data, updated_at = now()
            """
        )
    )


def downgrade() -> None:
    op.drop_index("provider_referred_by_idx", table_name="provider")
    op.drop_constraint("fk_provider_referred_by", "provider", type_="foreignkey")
    op.drop_column("provider", "referred_by")
    op.drop_index("ix_booking_document_booking_id", table_name="booking_document")
    op.drop_table("booking_document")
    op.drop_column("booked_service", "cycleReminderLog")
    op.drop_column("booked_service", "clearanceMeta")
