"""Unit tests for recurring clearance math and booking detail enrichment."""

from app.core.services.admin.booking_service import BookingAdminService
from app.domain.booking import BookingDetailDomain


def test_suggest_clearance_under_threshold_other_company():
    res = BookingAdminService.suggest_clearance(10000.0, False, "half")
    assert res["platformFee"] == 1000.0
    assert res["customerMonthly"] == 11000.0
    assert res["agreementFee"] == 1500.0
    assert res["firstDayDue"] == 7000.0  # half (5500) + 1500 agreement
    assert res["firstMonthTotal"] == 12500.0


def test_suggest_clearance_at_or_above_threshold_ereft_full_plan():
    res = BookingAdminService.suggest_clearance(20000.0, True, "full")
    assert res["platformFee"] == 2000.0
    assert res["customerMonthly"] == 22000.0
    assert res["agreementFee"] == 6000.0  # 30% of salary
    assert res["firstDayDue"] == 28000.0  # full + agreement


def test_compute_clearance_meta_shape():
    meta = BookingAdminService.compute_clearance_meta(15000.0, "half", False)
    assert meta == {
        "providerSalary": 15000.0,
        "paymentPlan": "half",
        "fromEreft": False,
        "customerMonthly": 16000.0,
        "platformFee": 1000.0,
        "agreementFeeFirstMonth": 2250.0,
    }


def test_enrich_clearance_derives_from_company_name():
    svc = object.__new__(BookingAdminService)
    booking = BookingDetailDomain(
        id=__import__("uuid").uuid4(),
        provider_id=__import__("uuid").uuid4(),
        company_name="Ereft Trading PLC",
    )
    svc._enrich_clearance(booking)
    assert booking.from_ereft is True
    assert booking.clearance_suggestion is None

    booking2 = BookingDetailDomain(
        id=__import__("uuid").uuid4(),
        provider_id=__import__("uuid").uuid4(),
        company_name="Acme Agency",
        clearance_meta={"providerSalary": 10000.0, "paymentPlan": "half"},
    )
    svc._enrich_clearance(booking2)
    assert booking2.from_ereft is False
    assert booking2.clearance_meta["fromEreft"] is False
    assert booking2.clearance_suggestion is not None
    assert booking2.clearance_suggestion["platformFee"] == 1000.0
