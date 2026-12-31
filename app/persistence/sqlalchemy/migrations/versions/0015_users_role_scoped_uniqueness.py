"""Add role column and role-scoped unique indexes to users table.

Revision ID: 0015_users_role_scoped_uniqueness
Revises: 0014_relax_nullable_cols
Create Date: 2026-11-29 14:05:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015_users_role_uniqueness"
down_revision: Union[str, Sequence[str], None] = "0014_relax_nullable_cols"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "ALTER TABLE \"users\" ADD COLUMN IF NOT EXISTS \"role\" TEXT NOT NULL DEFAULT 'customer'"
        )
    )
    op.execute(sa.text('CREATE INDEX IF NOT EXISTS "ix_users_role" ON "users" ("role")'))

    # Drop legacy global email uniqueness so the same email can exist for both customer and provider.
    op.execute(sa.text('ALTER TABLE "users" DROP CONSTRAINT IF EXISTS "users_email_key"'))
    op.execute(sa.text('DROP INDEX IF EXISTS "ix_users_email"'))
    op.execute(sa.text('CREATE INDEX IF NOT EXISTS "ix_users_email" ON "users" ("email")'))

    op.execute(
        sa.text(
            'CREATE UNIQUE INDEX IF NOT EXISTS "uq_users_email_role" '
            'ON "users" (lower("email"), "role") '
            'WHERE "email" IS NOT NULL AND "deleted_at" IS NULL'
        )
    )
    op.execute(
        sa.text(
            'CREATE UNIQUE INDEX IF NOT EXISTS "uq_users_phone_role" '
            'ON "users" ("phone", "role") '
            'WHERE "phone" IS NOT NULL AND "deleted_at" IS NULL'
        )
    )


def downgrade() -> None:
    op.execute(sa.text('DROP INDEX IF EXISTS "uq_users_phone_role"'))
    op.execute(sa.text('DROP INDEX IF EXISTS "uq_users_email_role"'))
    op.execute(sa.text('DROP INDEX IF EXISTS "ix_users_role"'))
    op.execute(sa.text('ALTER TABLE "users" DROP COLUMN IF EXISTS "role"'))
