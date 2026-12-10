"""Enforce foreign keys for customer and customer-linked tables, and convert service_offer IDs to UUID.

Revision ID: 0019_enforce_customer_fks
Revises: 0018_normalize_booked_service
Create Date: 2026-12-09 15:40:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019_enforce_customer_fks"
down_revision: Union[str, Sequence[str], None] = "0018_normalize_booked_service"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID_REGEX = "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"

_NEW_INDEXES = (
    ("ix_payments_booking_id", "payments", ["booking_id"]),
    ("ix_review_customer_customerId", "review_customer", ["customerId"]),
    ("ix_review_customer_bookingId", "review_customer", ["bookingId"]),
    ("ix_job_request_customerId", "job_request", ["customerId"]),
    ("ix_notifications_customerId", "notifications", ["customerId"]),
    ("ix_service_offer_service_id", "service_offer", ["service_id"]),
    ("ix_service_offer_customer_id", "service_offer", ["customer_id"]),
    ("ix_service_offer_provider_id", "service_offer", ["provider_id"]),
)

_FOREIGN_KEYS = (
    ("fk_customer_user_id", "customer", "users", ["user_id"], ["id"], "SET NULL"),
    ("fk_customers_service_customer_id", "customers_service", "customer", ["customer_id"], ["id"], "CASCADE"),
    (
        "fk_customer_service_details_customer_service_id",
        "customer_service_details",
        "customers_service",
        ["customer_service_id"],
        ["id"],
        "CASCADE",
    ),
    ("fk_provider_customer_customer_id", "provider_customer", "customer", ["customer_id"], ["id"], "CASCADE"),
    ("fk_provider_customer_provider_id", "provider_customer", "provider", ["provider_id"], ["id"], "CASCADE"),
    ("fk_payments_customer_id", "payments", "customer", ["customer_id"], ["id"], "RESTRICT"),
    ("fk_payments_booking_id", "payments", "booked_service", ["booking_id"], ["id"], "SET NULL"),
    ("fk_wallet_transaction_customer_id", "wallet_transaction", "customer", ["customer_id"], ["id"], "SET NULL"),
    ("fk_wallet_transaction_provider_id", "wallet_transaction", "provider", ["provider_id"], ["id"], "SET NULL"),
    ("fk_review_customer_customerId", "review_customer", "customer", ["customerId"], ["id"], "SET NULL"),
    ("fk_review_customer_serviceId", "review_customer", "service", ["serviceId"], ["id"], "CASCADE"),
    ("fk_review_customer_bookingId", "review_customer", "booked_service", ["bookingId"], ["id"], "SET NULL"),
    ("fk_notification_customer_id", "notification", "customer", ["customer_id"], ["id"], "CASCADE"),
    ("fk_notification_provider_id", "notification", "provider", ["provider_id"], ["id"], "CASCADE"),
    ("fk_notification_handyman_id", "notification", "handyman", ["handyman_id"], ["id"], "SET NULL"),
    ("fk_notification_booking_id", "notification", "booked_service", ["booking_id"], ["id"], "SET NULL"),
    ("fk_notifications_user_id", "notifications", "users", ["user_id"], ["id"], "CASCADE"),
    ("fk_notifications_customerId", "notifications", "customer", ["customerId"], ["id"], "CASCADE"),
    ("fk_notifications_providerId", "notifications", "provider", ["providerId"], ["id"], "CASCADE"),
    ("fk_notifications_handymanId", "notifications", "handyman", ["handymanId"], ["id"], "SET NULL"),
    ("fk_job_request_customerId", "job_request", "customer", ["customerId"], ["id"], "SET NULL"),
    ("fk_job_request_providerId", "job_request", "provider", ["providerId"], ["id"], "SET NULL"),
    ("fk_job_request_serviceId", "job_request", "service", ["serviceId"], ["id"], "SET NULL"),
    ("fk_opportunities_customer_id", "opportunities", "customer", ["customer_id"], ["id"], "SET NULL"),
    ("fk_opportunities_provider_id", "opportunities", "provider", ["provider_id"], ["id"], "CASCADE"),
    ("fk_feedback_user_id", "feedback", "users", ["user_id"], ["id"], "SET NULL"),
    ("fk_service_offer_service_id", "service_offer", "service", ["service_id"], ["id"], "CASCADE"),
    ("fk_service_offer_customer_id", "service_offer", "customer", ["customer_id"], ["id"], "CASCADE"),
    ("fk_service_offer_provider_id", "service_offer", "provider", ["provider_id"], ["id"], "CASCADE"),
    ("fk_service_offer_booking_id", "service_offer", "booked_service", ["booking_id"], ["id"], "SET NULL"),
)


def _cast_service_offer_col_to_uuid(col: str, *, nullable: bool) -> None:
    op.execute(
        sa.text(
            f"""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'service_offer'
                      AND column_name = '{col}'
                      AND data_type <> 'uuid'
                ) THEN
                    ALTER TABLE service_offer
                    ALTER COLUMN "{col}" TYPE UUID
                    USING CASE
                        WHEN "{col}" IS NULL OR btrim("{col}") = '' THEN NULL
                        WHEN "{col}" ~ '{_UUID_REGEX}' THEN "{col}"::uuid
                        ELSE NULL
                    END;
                END IF;
            END $$;
            """
        )
    )
    if not nullable:
        op.execute(sa.text(f'DELETE FROM service_offer WHERE "{col}" IS NULL'))
        op.alter_column("service_offer", col, nullable=False)


def upgrade() -> None:
    # Ensure columns referenced by FKs exist on older/manual schemas
    op.execute(sa.text('ALTER TABLE review_customer ADD COLUMN IF NOT EXISTS "bookingId" UUID'))
    op.execute(sa.text('ALTER TABLE notifications ADD COLUMN IF NOT EXISTS "customerId" UUID'))
    op.execute(sa.text('ALTER TABLE notifications ADD COLUMN IF NOT EXISTS "providerId" UUID'))
    op.execute(sa.text('ALTER TABLE notifications ADD COLUMN IF NOT EXISTS "handymanId" UUID'))

    # Ensure wallet_transaction.amount matches WalletTransaction ORM (TEXT) on fresh Alembic DBs
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'wallet_transaction'
                      AND column_name = 'amount'
                      AND data_type <> 'text'
                ) THEN
                    ALTER TABLE wallet_transaction
                    ALTER COLUMN amount TYPE TEXT USING amount::text;
                END IF;
            END $$;
            """
        )
    )

    # 1. Convert service_offer ID columns back from TEXT to UUID safely
    for req_col in ("service_id", "customer_id", "provider_id"):
        op.execute(
            sa.text(
                f'DELETE FROM service_offer WHERE "{req_col}" IS NOT NULL '
                f'AND "{req_col}"::text !~ \'{_UUID_REGEX}\''
            )
        )
        _cast_service_offer_col_to_uuid(req_col, nullable=False)
    _cast_service_offer_col_to_uuid("booking_id", nullable=True)

    # 2. Clean orphaned rows before adding foreign key constraints
    op.execute(
        sa.text(
            "UPDATE customer SET user_id = NULL "
            "WHERE user_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = customer.user_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM customers_service "
            "WHERE customer_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = customers_service.customer_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM customer_service_details "
            "WHERE customer_service_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM customers_service cs WHERE cs.id = customer_service_details.customer_service_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM provider_customer "
            "WHERE NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = provider_customer.customer_id) "
            "OR NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = provider_customer.provider_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM payments "
            "WHERE customer_id IS NULL "
            "OR NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = payments.customer_id)"
        )
    )
    op.alter_column("payments", "customer_id", nullable=False)
    op.execute(
        sa.text(
            "UPDATE payments SET booking_id = NULL "
            "WHERE booking_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM booked_service b WHERE b.id = payments.booking_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE wallet_transaction SET customer_id = NULL "
            "WHERE customer_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = wallet_transaction.customer_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE wallet_transaction SET provider_id = NULL "
            "WHERE provider_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = wallet_transaction.provider_id)"
        )
    )
    op.execute(
        sa.text(
            'UPDATE review_customer SET "customerId" = NULL '
            'WHERE "customerId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = review_customer."customerId")'
        )
    )
    op.execute(
        sa.text(
            'DELETE FROM review_customer '
            'WHERE "serviceId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM service s WHERE s.id = review_customer."serviceId")'
        )
    )
    op.execute(
        sa.text(
            'UPDATE review_customer SET "bookingId" = NULL '
            'WHERE "bookingId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM booked_service b WHERE b.id = review_customer."bookingId")'
        )
    )
    op.execute(
        sa.text(
            "UPDATE notification SET customer_id = NULL "
            "WHERE customer_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = notification.customer_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE notification SET provider_id = NULL "
            "WHERE provider_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = notification.provider_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE notification SET handyman_id = NULL "
            "WHERE handyman_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM handyman h WHERE h.id = notification.handyman_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE notification SET booking_id = NULL "
            "WHERE booking_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM booked_service b WHERE b.id = notification.booking_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM notifications "
            "WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.id = notifications.user_id)"
        )
    )
    op.execute(
        sa.text(
            'UPDATE notifications SET "customerId" = NULL '
            'WHERE "customerId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = notifications."customerId")'
        )
    )
    op.execute(
        sa.text(
            'UPDATE notifications SET "providerId" = NULL '
            'WHERE "providerId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = notifications."providerId")'
        )
    )
    op.execute(
        sa.text(
            'UPDATE notifications SET "handymanId" = NULL '
            'WHERE "handymanId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM handyman h WHERE h.id = notifications."handymanId")'
        )
    )
    op.execute(
        sa.text(
            'UPDATE job_request SET "customerId" = NULL '
            'WHERE "customerId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = job_request."customerId")'
        )
    )
    op.execute(
        sa.text(
            'UPDATE job_request SET "providerId" = NULL '
            'WHERE "providerId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = job_request."providerId")'
        )
    )
    op.execute(
        sa.text(
            'UPDATE job_request SET "serviceId" = NULL '
            'WHERE "serviceId" IS NOT NULL AND NOT EXISTS (SELECT 1 FROM service s WHERE s.id = job_request."serviceId")'
        )
    )
    op.execute(
        sa.text(
            "UPDATE opportunities SET customer_id = NULL "
            "WHERE customer_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = opportunities.customer_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM opportunities "
            "WHERE NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = opportunities.provider_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE feedback SET user_id = NULL "
            "WHERE user_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = feedback.user_id)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM service_offer "
            "WHERE NOT EXISTS (SELECT 1 FROM service s WHERE s.id = service_offer.service_id) "
            "OR NOT EXISTS (SELECT 1 FROM customer c WHERE c.id = service_offer.customer_id) "
            "OR NOT EXISTS (SELECT 1 FROM provider p WHERE p.id = service_offer.provider_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE service_offer SET booking_id = NULL "
            "WHERE booking_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM booked_service b WHERE b.id = service_offer.booking_id)"
        )
    )

    # 3. Create supporting indexes
    for idx_name, table, cols in _NEW_INDEXES:
        quoted_cols = ", ".join(f'"{c}"' for c in cols)
        op.execute(sa.text(f'CREATE INDEX IF NOT EXISTS "{idx_name}" ON "{table}" ({quoted_cols})'))

    # 4. Enforce foreign keys
    for fk_name, src_table, tgt_table, src_cols, tgt_cols, ondelete in _FOREIGN_KEYS:
        op.create_foreign_key(
            fk_name,
            src_table,
            tgt_table,
            src_cols,
            tgt_cols,
            ondelete=ondelete,
        )


def downgrade() -> None:
    for fk_name, src_table, *_ in reversed(_FOREIGN_KEYS):
        op.drop_constraint(fk_name, src_table, type_="foreignkey")

    for idx_name, *_ in reversed(_NEW_INDEXES):
        op.execute(sa.text(f'DROP INDEX IF EXISTS "{idx_name}"'))

    op.alter_column("payments", "customer_id", nullable=True)

    for col in ("booking_id", "provider_id", "customer_id", "service_id"):
        op.execute(sa.text(f'ALTER TABLE service_offer ALTER COLUMN "{col}" TYPE TEXT USING "{col}"::text'))
