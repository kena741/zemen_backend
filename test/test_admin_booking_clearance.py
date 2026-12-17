from app.api.v1.routers.admin.bookings import _build_clearance_meta, _missing_column_name


def test_build_clearance_meta_basic() -> None:
    meta, fee = _build_clearance_meta(
        {"providerSalary": 10000, "paymentPlan": "half"}, {}
    )
    assert fee == 1000.0
    assert meta["customerMonthly"] == 11000.0
    assert meta["agreementFeeFirstMonth"] == 1500.0
    assert meta["paymentPlan"] == "half"


def test_build_clearance_meta_high_salary_ereft() -> None:
    meta, fee = _build_clearance_meta(
        {"providerSalary": 25000, "paymentPlan": "full"}, {"fromEreft": True}
    )
    assert fee == 2000.0
    assert meta["customerMonthly"] == 27000.0
    assert meta["agreementFeeFirstMonth"] == 7500.0
    assert meta["paymentPlan"] == "full"


def test_build_clearance_meta_rejects_missing_salary() -> None:
    assert _build_clearance_meta({}, {}) is None
    assert _build_clearance_meta(None, {}) is None


class _FakeOrig(Exception):
    def __init__(self, message: str, sqlstate: str | None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class _FakeDbError(Exception):
    def __init__(self, message: str, sqlstate: str | None) -> None:
        super().__init__(message)
        self.orig = _FakeOrig(message, sqlstate)


def test_missing_column_name_detects_undefined_column() -> None:
    exc = _FakeDbError('column "clearanceMeta" of relation "booked_service" does not exist', "42703")
    assert _missing_column_name(exc) == "clearanceMeta"
    exc = _FakeDbError('column "adminCommission" of relation "booked_service" does not exist', "42703")
    assert _missing_column_name(exc) == "adminCommission"


def test_missing_column_name_ignores_other_errors() -> None:
    assert _missing_column_name(_FakeDbError('connection closed', "08006")) is None
    assert _missing_column_name(RuntimeError('column clearanceMeta missing')) is None


def test_missing_column_name_detects_hire_column() -> None:
    exc = _FakeDbError('column "hire_stage" of relation "booked_service" does not exist', "42703")
    assert _missing_column_name(exc) == "hire_stage"


def test_update_booking_request_accepts_hire_fields() -> None:
    from app.api.v1.schemas.admin.requests.bookings import UpdateBookingClearanceRequest

    body = UpdateBookingClearanceRequest.model_validate(
        {
            "hire_stage": "testing",
            "testing_started_at": "2026-12-17T00:00:00.000Z",
            "testing_ends_at": "2026-12-19T00:00:00.000Z",
            "admin_note": "Trial started",
        }
    )
    assert body.hire_stage == "testing"
    assert body.testing_started_at is not None
    assert body.admin_note == "Trial started"


def test_to_domain_defaults_when_hire_fields_absent() -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from uuid import uuid4

    from app.persistence.repositories.booking_admin_repo import BookingAdminRepository

    entity = SimpleNamespace(
        id=uuid4(),
        provider_id=uuid4(),
        customer_id=uuid4(),
        service_id=uuid4(),
        service_name="Service",
        first_name="A",
        last_name="B",
        phone_number="091",
        email=None,
        price=100,
        total_amount=100,
        quantity=1,
        booking_date=datetime.now(timezone.utc),
        payment_completed=False,
        payment_status="pending_payment",
        payment_type=None,
        status="pending",
        description=None,
        booking_address=None,
        admin_commission=None,
        admin_note=None,
        is_archived=False,
        created_at=datetime.now(timezone.utc),
    )
    repo = BookingAdminRepository(session=None)  # type: ignore[arg-type]
    domain = repo.to_domain(entity)
    assert domain.hire_stage is None
    assert domain.testing_started_at is None
    assert domain.testing_ends_at is None
    assert domain.hire_cancelled_from is None
    assert domain.needs_discussion is False
