"""Normalize provider walletAmount, wallet_transaction.amount, and withdrawal_history.amount to NUMERIC(12, 2).

Revision ID: 0022_wallet_amounts_numeric
Revises: 0021_normalize_chat_notif
Create Date: 2026-12-17 15:45:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022_wallet_amounts_numeric"
down_revision: Union[str, Sequence[str], None] = "0021_normalize_chat_notif"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NUM_REGEX = r"^-?[0-9]+(\.[0-9]+)?$"


def upgrade() -> None:
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'provider'
                      AND column_name = 'walletAmount'
                      AND data_type <> 'numeric'
                ) THEN
                    ALTER TABLE provider ALTER COLUMN "walletAmount" DROP DEFAULT;
                    ALTER TABLE provider
                    ALTER COLUMN "walletAmount" TYPE NUMERIC(12, 2)
                    USING (
                        CASE
                            WHEN trim(COALESCE("walletAmount", '')) ~ '{_NUM_REGEX}'
                            THEN trim("walletAmount")::numeric(12, 2)
                            ELSE 0
                        END
                    );
                    ALTER TABLE provider ALTER COLUMN "walletAmount" SET DEFAULT 0;
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'wallet_transaction'
                      AND column_name = 'amount'
                      AND data_type <> 'numeric'
                ) THEN
                    ALTER TABLE wallet_transaction ALTER COLUMN amount DROP DEFAULT;
                    ALTER TABLE wallet_transaction
                    ALTER COLUMN amount TYPE NUMERIC(12, 2)
                    USING (
                        CASE
                            WHEN trim(COALESCE(amount, '')) ~ '{_NUM_REGEX}'
                            THEN trim(amount)::numeric(12, 2)
                            ELSE NULL
                        END
                    );
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'withdrawal_history'
                      AND column_name = 'amount'
                      AND data_type <> 'numeric'
                ) THEN
                    ALTER TABLE withdrawal_history ALTER COLUMN amount DROP DEFAULT;
                    ALTER TABLE withdrawal_history
                    ALTER COLUMN amount TYPE NUMERIC(12, 2)
                    USING (
                        CASE
                            WHEN trim(COALESCE(amount, '')) ~ '{_NUM_REGEX}'
                            THEN trim(amount)::numeric(12, 2)
                            ELSE NULL
                        END
                    );
                END IF;
            END $$;
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'withdrawal_history'
                      AND column_name = 'amount'
                      AND data_type = 'numeric'
                ) THEN
                    ALTER TABLE withdrawal_history
                    ALTER COLUMN amount TYPE TEXT USING amount::text;
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'wallet_transaction'
                      AND column_name = 'amount'
                      AND data_type = 'numeric'
                ) THEN
                    ALTER TABLE wallet_transaction
                    ALTER COLUMN amount TYPE TEXT USING amount::text;
                END IF;

                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'provider'
                      AND column_name = 'walletAmount'
                      AND data_type = 'numeric'
                ) THEN
                    ALTER TABLE provider ALTER COLUMN "walletAmount" DROP DEFAULT;
                    ALTER TABLE provider
                    ALTER COLUMN "walletAmount" TYPE TEXT USING COALESCE("walletAmount"::text, '0');
                    ALTER TABLE provider ALTER COLUMN "walletAmount" SET DEFAULT '0';
                END IF;
            END $$;
            """
        )
    )
