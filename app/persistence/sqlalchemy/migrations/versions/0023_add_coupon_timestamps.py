"""Add automatic timestamps (created_at server default and updated_at column) to coupon.

Revision ID: 0023_add_coupon_timestamps
Revises: 0022_wallet_amounts_numeric
Create Date: 2026-12-17 15:46:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023_add_coupon_timestamps"
down_revision: Union[str, Sequence[str], None] = "0022_wallet_amounts_numeric"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("ALTER TABLE coupon ALTER COLUMN created_at SET DEFAULT now()"))
    op.execute(
        sa.text(
            "ALTER TABLE coupon ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now()"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("ALTER TABLE coupon DROP COLUMN IF EXISTS updated_at"))
    op.execute(sa.text("ALTER TABLE coupon ALTER COLUMN created_at DROP DEFAULT"))
