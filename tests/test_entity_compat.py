"""Betegna column names/types must stay compatible with the SQLAlchemy entities."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import inspect as sa_inspect, select, text
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB, UUID, asyncpg
from sqlalchemy import Uuid as SAUuid

from app.api.v1.schemas.booking import BookingOut
from app.persistence.sqlalchemy.base import Base
from app.persistence.sqlalchemy import models as _models  # noqa: F401

FIXTURE = Path(__file__).parent / "fixtures" / "betegna_columns.json"

# Legacy hashes / staff notes — never select these through the ORM.
INTENTIONALLY_UNMAPPED = {
    ("customer", "password"),
    ("customer", "admin_note"),
    ("provider", "password"),
    ("provider", "admin_note"),
    ("handyman", "password"),
}

# Tables verified directly against the live Alembic-migrated PostgreSQL schema.
ALEMBIC_VERIFIED_TABLES = {
    "service",
    "service_likes",
    "booked_service",
    "payments",
    "users",
    "document_deliveries",
    "provider_document_requests",
    "chat_conversations",
    "chat_participants",
    "chat_messages",
    "notification",
    "coupon",
}

ALEMBIC_LEGACY_UNMAPPED = {
    # Created in 0003_catalog.py before feature request workflow was simplified.
    ("service", "feature_approved_at"),
    ("service", "feature_rejection_reason"),
}

_BUILTIN_UDTS = {
    "uuid": "uuid",
    "text": "text",
    "bool": "bool",
    "numeric": "numeric",
    "timestamptz": "timestamptz",
    "timestamp": "timestamp",
    "date": "date",
    "jsonb": "jsonb",
    "int8": "int8",
    "int4": "int4",
    "int2": "smallinteger",
    "float8": "float8",
    "_text": "array_text",
    "_jsonb": "array_jsonb",
    "_uuid": "array_uuid",
}


def _kind(col) -> str:
    t = col.type
    if isinstance(t, ENUM):
        return f"enum:{t.name}"
    if isinstance(t, (UUID, SAUuid)):
        return "uuid"
    if isinstance(t, JSONB):
        return "jsonb"
    if isinstance(t, ARRAY):
        item = t.item_type
        if isinstance(item, (UUID, SAUuid)):
            return "array_uuid"
        if isinstance(item, JSONB):
            return "array_jsonb"
        return "array_text"
    name = t.__class__.__name__
    return {
        "Text": "text",
        "Boolean": "bool",
        "Numeric": "numeric",
        "DateTime": "timestamptz" if getattr(t, "timezone", False) else "timestamp",
        "BigInteger": "int8",
        "Integer": "int4",
        "Float": "float8",
        "Uuid": "uuid",
    }.get(name, name.lower())


def _live_kind(udt: str) -> str:
    return _BUILTIN_UDTS.get(udt, f"enum:{udt}")


def _live() -> dict[str, dict[str, dict]]:
    return json.loads(FIXTURE.read_text())


def test_mapped_columns_match_live_betegna_types():
    live = _live()
    extras: list[str] = []
    mismatches: list[str] = []
    for mapper in Base.registry.mappers:
        table = mapper.local_table.name
        if table not in live:
            continue
        live_cols = live[table]
        for col in sa_inspect(mapper.class_).columns:
            if col.name not in live_cols:
                extras.append(f"{table}.{col.name}")
                continue
            got = _kind(col)
            want = _live_kind(live_cols[col.name]["udt"])
            if got != want:
                mismatches.append(f"{table}.{col.name}: model={got} live={want}")
    assert extras == [] and mismatches == [], (
        f"Schema drift detected: extras={extras}, mismatches={mismatches}"
    )


def test_only_intentional_live_columns_are_unmapped():
    live = _live()
    leftover: list[str] = []
    for mapper in Base.registry.mappers:
        table = mapper.local_table.name
        if table not in live:
            continue
        mapped = {c.name for c in sa_inspect(mapper.class_).columns}
        for col in live[table]:
            if col in mapped or (table, col) in INTENTIONALLY_UNMAPPED:
                continue
            leftover.append(f"{table}.{col}")
    assert leftover == []


async def test_normalized_tables_match_alembic_schema(test_engine):
    """Verify normalized and recently added tables directly against Alembic-migrated PostgreSQL."""
    async with test_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT table_name, column_name, udt_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = ANY(:tables)
                    """
                ),
                {"tables": sorted(ALEMBIC_VERIFIED_TABLES)},
            )
        ).fetchall()

    live: dict[str, dict[str, str]] = {}
    for table_name, col_name, udt_name in rows:
        live.setdefault(table_name, {})[col_name] = udt_name

    missing_tables = sorted(ALEMBIC_VERIFIED_TABLES - set(live))
    assert missing_tables == []

    extras: list[str] = []
    mismatches: list[str] = []
    leftover: list[str] = []

    for mapper in Base.registry.mappers:
        table = mapper.local_table.name
        if table not in ALEMBIC_VERIFIED_TABLES:
            continue
        live_cols = live[table]
        mapped_cols = list(sa_inspect(mapper.class_).columns)
        for col in mapped_cols:
            if col.name not in live_cols:
                extras.append(f"{table}.{col.name}")
                continue
            got = _kind(col)
            want = _live_kind(live_cols[col.name])
            if got != want:
                mismatches.append(f"{table}.{col.name}: model={got} live={want}")
        mapped_names = {c.name for c in mapped_cols}
        for col_name in live_cols:
            if col_name not in mapped_names and (table, col_name) not in ALEMBIC_LEGACY_UNMAPPED:
                leftover.append(f"{table}.{col_name}")

    assert extras == [] and mismatches == [] and leftover == [], (
        f"Alembic schema drift: extras={extras}, mismatches={mismatches}, leftover={leftover}"
    )


async def test_wallet_amounts_and_coupon_timestamps_in_alembic_schema(test_engine):
    """Verify wallet amount columns are numeric and coupon has created_at/updated_at after migrations 0022/0023."""
    async with test_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT table_name, column_name, data_type
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND (
                        (table_name = 'provider' AND column_name = 'walletAmount')
                        OR (table_name = 'wallet_transaction' AND column_name = 'amount')
                        OR (table_name = 'withdrawal_history' AND column_name = 'amount')
                        OR (table_name = 'coupon' AND column_name IN ('created_at', 'updated_at'))
                      )
                    """
                )
            )
        ).fetchall()
    found = {(t, c): dt for t, c, dt in rows}
    assert found[("provider", "walletAmount")] == "numeric"
    assert found[("wallet_transaction", "amount")] == "numeric"
    assert found[("withdrawal_history", "amount")] == "numeric"
    assert found[("coupon", "created_at")] == "timestamp with time zone"
    assert found[("coupon", "updated_at")] == "timestamp with time zone"


async def test_customer_foreign_keys_enforced_in_alembic_schema(test_engine):
    """Verify all Phase 1 customer-related foreign keys exist after alembic upgrade head."""
    expected_fks = {
        "fk_customer_user_id",
        "fk_customers_service_customer_id",
        "fk_customer_service_details_customer_service_id",
        "fk_provider_customer_customer_id",
        "fk_provider_customer_provider_id",
        "fk_payments_customer_id",
        "fk_payments_booking_id",
        "fk_wallet_transaction_customer_id",
        "fk_wallet_transaction_provider_id",
        "fk_review_customer_customerId",
        "fk_review_customer_serviceId",
        "fk_review_customer_bookingId",
        "fk_notification_user_id",
        "fk_notification_sender_id",
        "fk_notification_customer_id",
        "fk_notification_provider_id",
        "fk_notification_handyman_id",
        "fk_notification_booking_id",
        "fk_chat_conversations_participant_one_id",
        "fk_chat_conversations_participant_two_id",
        "fk_chat_conversations_booking_id",
        "fk_chat_participants_conversation_id",
        "fk_chat_participants_user_id",
        "fk_chat_messages_conversation_id",
        "fk_chat_messages_sender_id",
        "fk_job_request_customerId",
        "fk_job_request_providerId",
        "fk_job_request_serviceId",
        "fk_opportunities_customer_id",
        "fk_opportunities_provider_id",
        "fk_feedback_user_id",
        "fk_service_offer_service_id",
        "fk_service_offer_customer_id",
        "fk_service_offer_provider_id",
        "fk_service_offer_booking_id",
    }
    async with test_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT conname
                    FROM pg_constraint
                    WHERE contype = 'f'
                      AND conname = ANY(:names)
                    """
                ),
                {"names": sorted(expected_fks)},
            )
        ).fetchall()

    found = {row[0] for row in rows}
    missing = sorted(expected_fks - found)
    assert missing == [], f"Missing expected customer/offer foreign keys: {missing}"


def test_select_compiles_for_every_mapped_table():
    dialect = asyncpg.dialect()
    for mapper in Base.registry.mappers:
        sql = str(select(mapper.class_).compile(dialect=dialect))
        assert mapper.local_table.name in sql


def test_booking_out_exposes_flutter_booking_model_keys():
    aliases = {
        f.serialization_alias or f.alias or name
        for name, f in BookingOut.model_fields.items()
    }
    for key in (
        "serviceName",
        "bookingDate",
        "paymentCompleted",
        "otp",
        "startTime",
        "endTime",
        "holdTime",
        "extraChargeAmount",
        "extraChargeGst",
        "extraChargeModel",
        "postJob",
        "postJobPayment",
        "prePaymentExtraChargePayment",
        "nextCycleDue",
        "nextCycleNotifiedAt",
    ):
        assert key in aliases
