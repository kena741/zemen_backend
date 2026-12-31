"""Normalize chat into conversation/participant/message tables and unify notifications.

Revision ID: 0021_normalize_chat_notif
Revises: 0020_normalize_payments_table
Create Date: 2026-12-15 03:15:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0021_normalize_chat_notif"
down_revision: Union[str, Sequence[str], None] = "0020_normalize_payments_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Create normalized chat tables
    # ------------------------------------------------------------------
    op.create_table(
        "chat_conversations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("participant_one_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("participant_two_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_message_preview", sa.Text(), nullable=True),
        sa.Column("last_message_type", sa.Text(), nullable=True),
        sa.Column("last_media_url", sa.Text(), nullable=True),
        sa.Column("last_sender_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "participant_one_id <> participant_two_id",
            name="ck_chat_conversations_distinct_participants",
        ),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["booked_service.id"],
            name="fk_chat_conversations_booking_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["last_sender_id"],
            ["users.id"],
            name="fk_chat_conversations_last_sender_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["participant_one_id"],
            ["users.id"],
            name="fk_chat_conversations_participant_one_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["participant_two_id"],
            ["users.id"],
            name="fk_chat_conversations_participant_two_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "participant_one_id",
            "participant_two_id",
            name="uq_chat_conversations_pair",
        ),
    )
    op.create_index(
        "ix_chat_conversations_participant_one_id",
        "chat_conversations",
        ["participant_one_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_conversations_participant_two_id",
        "chat_conversations",
        ["participant_two_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_conversations_booking_id",
        "chat_conversations",
        ["booking_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_conversations_last_message_at",
        "chat_conversations",
        ["last_message_at"],
        unique=False,
    )

    op.create_table(
        "chat_participants",
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "unread_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "is_archived",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["chat_conversations.id"],
            name="fk_chat_participants_conversation_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_chat_participants_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("conversation_id", "user_id"),
    )
    op.create_index(
        "ix_chat_participants_user_id",
        "chat_participants",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "chat_messages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sender_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("client_message_id", sa.Text(), nullable=True),
        sa.Column(
            "message_type",
            sa.Text(),
            server_default=sa.text("'text'"),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("media_url", sa.Text(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "message_type IN ('text', 'image', 'video', 'audio', 'file')",
            name="ck_chat_messages_type",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["chat_conversations.id"],
            name="fk_chat_messages_conversation_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"],
            ["users.id"],
            name="fk_chat_messages_sender_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_chat_messages_conversation_id",
        "chat_messages",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_messages_sender_id",
        "chat_messages",
        ["sender_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_messages_created_at",
        "chat_messages",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_chat_messages_conversation_created_at",
        "chat_messages",
        ["conversation_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_chat_messages_client_id",
        "chat_messages",
        ["conversation_id", "sender_id", "client_message_id"],
        unique=True,
        postgresql_where=sa.text("client_message_id IS NOT NULL"),
    )

    # ------------------------------------------------------------------
    # 2. Drop legacy chat / chat_inbox tables (data lives in Supabase)
    # ------------------------------------------------------------------
    op.execute(sa.text("DROP TABLE IF EXISTS chat_inbox CASCADE"))
    op.execute(sa.text("DROP TABLE IF EXISTS chat CASCADE"))

    # ------------------------------------------------------------------
    # 3. Normalize `notification` and migrate+drop `notifications`
    # ------------------------------------------------------------------
    op.execute(sa.text("ALTER TABLE notification ADD COLUMN IF NOT EXISTS user_id UUID"))
    op.execute(sa.text("ALTER TABLE notification ADD COLUMN IF NOT EXISTS body TEXT"))
    op.execute(sa.text("ALTER TABLE notification ADD COLUMN IF NOT EXISTS data JSONB"))

    # Backfill body from legacy description/message columns when present
    op.execute(
        sa.text(
            """
            DO $$
            DECLARE
                has_desc BOOLEAN;
                has_msg BOOLEAN;
            BEGIN
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = 'notification' AND column_name = 'description'
                ) INTO has_desc;
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = 'notification' AND column_name = 'message'
                ) INTO has_msg;

                IF has_desc AND has_msg THEN
                    UPDATE notification SET body = COALESCE(body, description, message) WHERE body IS NULL;
                ELSIF has_desc THEN
                    UPDATE notification SET body = COALESCE(body, description) WHERE body IS NULL;
                ELSIF has_msg THEN
                    UPDATE notification SET body = COALESCE(body, message) WHERE body IS NULL;
                END IF;
            END $$;
            """
        )
    )

    # Backfill notification.user_id from linked customer/provider/handyman profiles
    op.execute(
        sa.text(
            """
            UPDATE notification n
            SET user_id = c.user_id
            FROM customer c
            WHERE n.user_id IS NULL AND n.customer_id = c.id AND c.user_id IS NOT NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE notification n
            SET user_id = p.user_id
            FROM provider p
            WHERE n.user_id IS NULL AND n.provider_id = p.id AND p.user_id IS NOT NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE notification n
            SET user_id = h.user_id
            FROM handyman h
            WHERE n.user_id IS NULL AND n.handyman_id = h.id AND h.user_id IS NOT NULL
            """
        )
    )

    # Migrate any rows from legacy `notifications` table before dropping it
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = 'notifications'
                ) THEN
                    INSERT INTO notification (
                        id,
                        user_id,
                        customer_id,
                        provider_id,
                        handyman_id,
                        sender_id,
                        booking_id,
                        recipient_role,
                        type,
                        title,
                        body,
                        data,
                        is_read,
                        created_at
                    )
                    SELECT
                        ns.id,
                        CASE WHEN EXISTS (SELECT 1 FROM users u WHERE u.id = ns.user_id) THEN ns.user_id ELSE NULL END,
                        ns."customerId",
                        ns."providerId",
                        ns."handymanId",
                        CASE WHEN ns."senderId" IS NOT NULL AND EXISTS (SELECT 1 FROM users u WHERE u.id = ns."senderId")
                             THEN ns."senderId" ELSE NULL END,
                        CASE WHEN ns."bookingId" IS NOT NULL
                                  AND EXISTS (SELECT 1 FROM booked_service b WHERE b.id = ns."bookingId")
                             THEN ns."bookingId" ELSE NULL END,
                        CASE
                            WHEN ns."providerId" IS NOT NULL THEN 'provider'
                            WHEN ns."handymanId" IS NOT NULL THEN 'handyman'
                            ELSE 'customer'
                        END,
                        COALESCE(NULLIF(btrim(ns.type), ''), 'general'),
                        ns.title,
                        COALESCE(ns.body, ns.description, ns.message),
                        ns.meta,
                        COALESCE(ns.is_read, ns.read, FALSE),
                        COALESCE(ns.created_at, now())
                    FROM notifications ns
                    ON CONFLICT (id) DO NOTHING;
                END IF;
            END $$;
            """
        )
    )

    op.execute(sa.text("DROP TABLE IF EXISTS notifications CASCADE"))

    # Drop superseded columns on notification
    op.execute(sa.text("ALTER TABLE notification DROP COLUMN IF EXISTS description"))
    op.execute(sa.text("ALTER TABLE notification DROP COLUMN IF EXISTS message"))

    # Clean up orphan user_id / sender_id references before adding FKs
    op.execute(
        sa.text(
            "UPDATE notification SET user_id = NULL "
            "WHERE user_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = notification.user_id)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE notification SET sender_id = NULL "
            "WHERE sender_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id = notification.sender_id)"
        )
    )

    # Normalize defaults and NOT NULL constraints on notification
    op.execute(sa.text("UPDATE notification SET created_at = now() WHERE created_at IS NULL"))
    op.execute(
        sa.text(
            "UPDATE notification SET recipient_role = 'customer' "
            "WHERE recipient_role IS NULL OR btrim(recipient_role) = ''"
        )
    )
    op.execute(
        sa.text("UPDATE notification SET type = 'general' WHERE type IS NULL OR btrim(type) = ''")
    )
    op.execute(sa.text("UPDATE notification SET is_read = FALSE WHERE is_read IS NULL"))

    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN id SET DEFAULT gen_random_uuid()"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN recipient_role SET DEFAULT 'customer'"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN recipient_role SET NOT NULL"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN type SET DEFAULT 'general'"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN type SET NOT NULL"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN is_read SET DEFAULT FALSE"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN is_read SET NOT NULL"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN created_at SET DEFAULT now()"))
    op.execute(sa.text("ALTER TABLE notification ALTER COLUMN created_at SET NOT NULL"))

    # Indexes & Foreign keys on notification
    op.execute(
        sa.text("CREATE INDEX IF NOT EXISTS ix_notification_user_id ON notification (user_id)")
    )
    op.execute(
        sa.text("CREATE INDEX IF NOT EXISTS ix_notification_handyman_id ON notification (handyman_id)")
    )
    op.execute(
        sa.text("CREATE INDEX IF NOT EXISTS ix_notification_booking_id ON notification (booking_id)")
    )
    op.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_notification_recipient_role ON notification (recipient_role)"
        )
    )
    op.execute(
        sa.text("CREATE INDEX IF NOT EXISTS ix_notification_created_at ON notification (created_at)")
    )

    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_notification_user_id') THEN
                    ALTER TABLE notification
                    ADD CONSTRAINT fk_notification_user_id
                    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_notification_sender_id') THEN
                    ALTER TABLE notification
                    ADD CONSTRAINT fk_notification_sender_id
                    FOREIGN KEY (sender_id) REFERENCES users (id) ON DELETE SET NULL;
                END IF;
            END $$;
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("ALTER TABLE notification DROP CONSTRAINT IF EXISTS fk_notification_sender_id"))
    op.execute(sa.text("ALTER TABLE notification DROP CONSTRAINT IF EXISTS fk_notification_user_id"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_notification_created_at"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_notification_recipient_role"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_notification_booking_id"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_notification_handyman_id"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_notification_user_id"))
    op.execute(sa.text("ALTER TABLE notification ADD COLUMN IF NOT EXISTS description TEXT"))
    op.execute(sa.text("UPDATE notification SET description = body WHERE description IS NULL"))
    op.execute(sa.text("ALTER TABLE notification DROP COLUMN IF EXISTS data"))
    op.execute(sa.text("ALTER TABLE notification DROP COLUMN IF EXISTS body"))
    op.execute(sa.text("ALTER TABLE notification DROP COLUMN IF EXISTS user_id"))

    op.drop_index("uq_chat_messages_client_id", table_name="chat_messages")
    op.drop_index("ix_chat_messages_conversation_created_at", table_name="chat_messages")
    op.drop_index("ix_chat_messages_created_at", table_name="chat_messages")
    op.drop_index("ix_chat_messages_sender_id", table_name="chat_messages")
    op.drop_index("ix_chat_messages_conversation_id", table_name="chat_messages")
    op.drop_table("chat_messages")

    op.drop_index("ix_chat_participants_user_id", table_name="chat_participants")
    op.drop_table("chat_participants")

    op.drop_index("ix_chat_conversations_last_message_at", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_booking_id", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_participant_two_id", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_participant_one_id", table_name="chat_conversations")
    op.drop_table("chat_conversations")
