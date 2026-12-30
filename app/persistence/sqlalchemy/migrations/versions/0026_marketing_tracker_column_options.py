"""Add dropdown options to marketing tracker columns.

Revision ID: 0026_marketing_tracker_column_options
Revises: 0025_booking_detail_fields
Create Date: 2026-12-30 10:30:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0026_marketing_tracker_column_options"
down_revision: Union[str, Sequence[str], None] = "0025_booking_detail_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "marketing_tracker_column",
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("marketing_tracker_column", "options")
