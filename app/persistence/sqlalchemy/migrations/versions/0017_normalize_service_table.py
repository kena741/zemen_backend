"""Normalize service table, add service_likes, and convert columns to snake_case.

Revision ID: 0017_normalize_service_table
Revises: 0016_provider_doc_workflows
Create Date: 2026-12-03 15:45:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_normalize_service_table"
down_revision: Union[str, Sequence[str], None] = "0016_provider_doc_workflows"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Drop denormalized / duplicate columns
    op.drop_column("service", "categoryModel")
    op.drop_column("service", "subCategoryModel")
    op.drop_column("service", "position")
    op.drop_column("service", "likedUser")
    op.drop_column("service", "liked_users")

    # 2. Rename camelCase columns to snake_case
    op.alter_column("service", "serviceName", new_column_name="service_name")
    op.alter_column("service", "categoryId", new_column_name="category_id")
    op.alter_column("service", "subCategoryId", new_column_name="sub_category_id")
    op.alter_column("service", "serviceLocationMode", new_column_name="service_location_mode")
    op.alter_column("service", "prePayment", new_column_name="pre_payment")
    op.alter_column("service", "prePaymentPercent", new_column_name="pre_payment_percent")
    op.alter_column("service", "serviceImage", new_column_name="service_image")
    op.alter_column("service", "reviewCount", new_column_name="review_count")
    op.alter_column("service", "reviewSum", new_column_name="review_sum")
    op.alter_column("service", "createdAt", new_column_name="created_at")
    op.alter_column("service", "isArchived", new_column_name="is_archived")

    # 3. Convert column types & defaults
    op.execute(
        """
        ALTER TABLE service
        ALTER COLUMN discount TYPE NUMERIC
        USING CASE
            WHEN discount ~ '^-?[0-9]+(\\.[0-9]+)?$' THEN discount::numeric
            ELSE NULL
        END
        """
    )
    op.execute(
        """
        ALTER TABLE service
        ALTER COLUMN service_image TYPE JSONB
        USING COALESCE(to_jsonb(service_image), '[]'::jsonb)
        """
    )
    op.alter_column(
        "service",
        "service_image",
        nullable=False,
        server_default=sa.text("'[]'::jsonb"),
    )
    op.alter_column("service", "active", nullable=False, server_default=sa.text("true"))
    op.execute("UPDATE service SET review_count = 0 WHERE review_count IS NULL")
    op.alter_column("service", "review_count", nullable=False, server_default=sa.text("0"))
    op.execute("UPDATE service SET review_sum = 0 WHERE review_sum IS NULL")
    op.alter_column("service", "review_sum", nullable=False, server_default=sa.text("0"))
    op.execute("UPDATE service SET is_archived = false WHERE is_archived IS NULL")
    op.alter_column("service", "is_archived", nullable=False, server_default=sa.text("false"))
    op.alter_column("service", "service_location_mode", server_default=sa.text("'onsite'"))
    op.alter_column("service", "pricing_type", server_default=sa.text("'ONE_TIME'"))
    op.alter_column("service", "type", server_default=sa.text("'fixed'"))

    # 4. Add foreign keys
    op.create_foreign_key("fk_service_provider_id", "service", "provider", ["provider_id"], ["id"])
    op.create_foreign_key("fk_service_category_id", "service", "category", ["category_id"], ["id"])
    op.create_foreign_key("fk_service_sub_category_id", "service", "sub_category", ["sub_category_id"], ["id"])

    # 5. Create normalized service_likes junction table
    op.create_table(
        "service_likes",
        sa.Column(
            "service_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("service.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )


def downgrade() -> None:
    op.drop_table("service_likes")

    op.drop_constraint("fk_service_sub_category_id", "service", type_="foreignkey")
    op.drop_constraint("fk_service_category_id", "service", type_="foreignkey")
    op.drop_constraint("fk_service_provider_id", "service", type_="foreignkey")

    op.alter_column("service", "type", server_default=None)
    op.alter_column("service", "pricing_type", server_default=None)
    op.alter_column("service", "service_location_mode", server_default=None)
    op.alter_column("service", "is_archived", nullable=True, server_default=None)
    op.alter_column("service", "review_sum", nullable=True, server_default=None)
    op.alter_column("service", "review_count", nullable=True, server_default=None)
    op.alter_column("service", "active", nullable=True, server_default=None)
    op.execute(
        """
        ALTER TABLE service
        ALTER COLUMN service_image TYPE TEXT[]
        USING ARRAY(SELECT jsonb_array_elements_text(service_image))
        """
    )
    op.alter_column("service", "service_image", nullable=False, server_default=None)
    op.execute("ALTER TABLE service ALTER COLUMN discount TYPE TEXT USING discount::text")

    op.alter_column("service", "is_archived", new_column_name="isArchived")
    op.alter_column("service", "created_at", new_column_name="createdAt")
    op.alter_column("service", "review_sum", new_column_name="reviewSum")
    op.alter_column("service", "review_count", new_column_name="reviewCount")
    op.alter_column("service", "service_image", new_column_name="serviceImage")
    op.alter_column("service", "pre_payment_percent", new_column_name="prePaymentPercent")
    op.alter_column("service", "pre_payment", new_column_name="prePayment")
    op.alter_column("service", "service_location_mode", new_column_name="serviceLocationMode")
    op.alter_column("service", "sub_category_id", new_column_name="subCategoryId")
    op.alter_column("service", "category_id", new_column_name="categoryId")
    op.alter_column("service", "service_name", new_column_name="serviceName")

    op.add_column("service", sa.Column("liked_users", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=True))
    op.add_column("service", sa.Column("likedUser", postgresql.ARRAY(sa.Text()), nullable=True))
    op.add_column("service", sa.Column("position", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column(
        "service",
        sa.Column("subCategoryModel", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "service",
        sa.Column("categoryModel", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
