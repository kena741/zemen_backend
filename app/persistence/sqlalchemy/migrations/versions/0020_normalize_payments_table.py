"""Normalize payments table columns, timestamps, constraints, and provider_ref uniqueness.

Revision ID: 0020_normalize_payments_table
Revises: 0019_enforce_customer_fks
Create Date: 2026-12-10 14:15:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020_normalize_payments_table"
down_revision: Union[str, Sequence[str], None] = "0019_enforce_customer_fks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Ensure canonical columns exist on Alembic-created schemas (0005 used older columns)
    op.execute(sa.text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS currency TEXT"))
    op.execute(
        sa.text(
            "ALTER TABLE payments ADD COLUMN IF NOT EXISTS status payment_status_enum NOT NULL DEFAULT 'pending_payment'"
        )
    )
    op.execute(sa.text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS payment_method TEXT"))
    op.execute(sa.text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS provider TEXT"))
    op.execute(sa.text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS provider_ref TEXT"))
    op.execute(sa.text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ"))

    # 2. Backfill from legacy 0005 columns when present, then drop legacy columns
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'payments'
                      AND column_name = 'payment_status'
                ) THEN
                    UPDATE payments
                    SET status = CASE payment_status
                        WHEN 'payment_approved_by_admin' THEN 'payment_approved_by_admin'::payment_status_enum
                        WHEN 'payment_rejected_by_admin' THEN 'payment_rejected_by_admin'::payment_status_enum
                        WHEN 'payment_completed' THEN 'payment_completed'::payment_status_enum
                        WHEN 'paid' THEN 'payment_completed'::payment_status_enum
                        WHEN 'payment_cancelled' THEN 'payment_cancelled'::payment_status_enum
                        ELSE 'pending_payment'::payment_status_enum
                    END
                    WHERE payment_status IS NOT NULL;
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'payments'
                      AND column_name = 'payment_type'
                ) THEN
                    UPDATE payments
                    SET payment_method = COALESCE(payment_method, payment_type)
                    WHERE payment_type IS NOT NULL;
                END IF;
            END $$;
            """
        )
    )

    for legacy_col in (
        "payment_type",
        "payment_status",
        "extra_charge_payment_status",
        "extra_charge_payment_type",
        "extra_charge_amount",
        "tax_amount",
    ):
        op.execute(sa.text(f"ALTER TABLE payments DROP COLUMN IF EXISTS {legacy_col}"))

    # 3. Ensure amount is NOT NULL and timestamps use TIMESTAMPTZ consistently with other models
    op.execute(sa.text("UPDATE payments SET amount = 0 WHERE amount IS NULL"))
    op.alter_column("payments", "amount", nullable=False)
    op.execute(sa.text("ALTER TABLE payments ALTER COLUMN status DROP DEFAULT"))

    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'payments'
                      AND column_name = 'created_at'
                      AND data_type = 'timestamp without time zone'
                ) THEN
                    ALTER TABLE payments
                    ALTER COLUMN created_at TYPE TIMESTAMPTZ
                    USING created_at AT TIME ZONE 'UTC';
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'payments'
                      AND column_name = 'updated_at'
                      AND data_type = 'timestamp without time zone'
                ) THEN
                    ALTER TABLE payments
                    ALTER COLUMN updated_at TYPE TIMESTAMPTZ
                    USING updated_at AT TIME ZONE 'UTC';
                END IF;
            END $$;
            """
        )
    )

    # 4. Partial unique index on provider_ref (deduplicate legacy duplicates safely if any exist)
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_indexes
                    WHERE schemaname = 'public'
                      AND tablename = 'payments'
                      AND indexname = 'uq_payments_provider_ref'
                ) AND NOT EXISTS (
                    SELECT 1 FROM payments
                    WHERE provider_ref IS NOT NULL
                    GROUP BY provider_ref
                    HAVING COUNT(*) > 1
                ) THEN
                    CREATE UNIQUE INDEX uq_payments_provider_ref
                    ON payments (provider_ref)
                    WHERE provider_ref IS NOT NULL;
                END IF;
            END $$;
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS uq_payments_provider_ref"))
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'payments'
                      AND column_name = 'created_at'
                      AND data_type = 'timestamp with time zone'
                ) THEN
                    ALTER TABLE payments
                    ALTER COLUMN created_at TYPE TIMESTAMP
                    USING created_at AT TIME ZONE 'UTC';
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'payments'
                      AND column_name = 'updated_at'
                      AND data_type = 'timestamp with time zone'
                ) THEN
                    ALTER TABLE payments
                    ALTER COLUMN updated_at TYPE TIMESTAMP
                    USING updated_at AT TIME ZONE 'UTC';
                END IF;
            END $$;
            """
        )
    )
