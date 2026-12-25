from app.core.services.booking_actions import PROVIDER_TRANSITIONS


def test_pending_can_accept_or_reject():
    assert PROVIDER_TRANSITIONS["pending"] == {"accepted", "rejected"}


def test_in_progress_hold_approval_and_extra_payment_flow():
    assert {"hold", "pending_approval", "pending_extra_payment", "completed"}.issubset(
        PROVIDER_TRANSITIONS["in_progress"]
    )
    assert {"in_progress", "pending_approval", "pending_extra_payment", "completed"}.issubset(
        PROVIDER_TRANSITIONS["hold"]
    )
    assert {"pending_approval", "completed", "in_progress"}.issubset(
        PROVIDER_TRANSITIONS["pending_extra_payment"]
    )
    assert PROVIDER_TRANSITIONS["pending_approval"] == {"completed"}


def test_completed_has_no_provider_forward():
    assert "completed" not in PROVIDER_TRANSITIONS or not PROVIDER_TRANSITIONS.get(
        "completed"
    )
