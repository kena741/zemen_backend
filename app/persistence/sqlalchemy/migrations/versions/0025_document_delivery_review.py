"""Add rejection_reason to document_deliveries for signed copy review.

Revision ID: 0025_document_delivery_review
Revises: 0024_customer_documents
Create Date: 2026-12-29 12:45:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025_document_delivery_review"
down_revision: Union[str, Sequence[str], None] = "0024_customer_documents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "document_deliveries",
        sa.Column("rejection_reason", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("document_deliveries", "rejection_reason")
