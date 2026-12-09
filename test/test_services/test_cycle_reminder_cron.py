"""Unit tests for auto-reminder candidate selection."""

from app.core.services.admin.booking_ops_service import BookingOpsAdminService


def test_rows_due_for_auto_send_picks_milestone_and_due_today() -> None:
    rows = [
        {
            "bookingId": "a",
            "kind": "cycle_end",
            "activeMilestone": 5,
            "logEntry": None,
            "daysLeft": 5,
            "logKey": "cycle_end:5",
        },
        {
            "bookingId": "b",
            "kind": "cycle_end",
            "activeMilestone": None,
            "logEntry": None,
            "daysLeft": 7,
            "logKey": "cycle_end:7",
        },
        {
            "bookingId": "c",
            "kind": "payment_due",
            "activeMilestone": None,
            "logEntry": None,
            "daysLeft": 0,
            "logKey": "payment_due:2026-12-09",
        },
        {
            "bookingId": "d",
            "kind": "payment_due",
            "activeMilestone": None,
            "logEntry": None,
            "daysLeft": 3,
            "logKey": "payment_due:2026-12-12",
        },
        {
            "bookingId": "e",
            "kind": "cycle_end",
            "activeMilestone": 3,
            "logEntry": {"sentAt": "2026-12-01T00:00:00Z"},
            "daysLeft": 3,
            "logKey": "cycle_end:3",
        },
    ]
    due = BookingOpsAdminService.rows_due_for_auto_send(rows)
    keys = {r["logKey"] for r in due}
    assert keys == {"cycle_end:5", "payment_due:2026-12-09"}
