"""Integration tests connecting FastAPI to the C++ pybind11 engine (API-04)."""

from datetime import date, datetime, time, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import ApiDomainError, register_exception_handlers
from app.services.cpp_engine import (
    AppointmentRecord,
    CppSchedulingEngine,
    ScheduleWindow,
)


def test_cpp_engine_health_via_fastapi_adapter() -> None:
    assert CppSchedulingEngine.health_status() == "calldoc-cpp-engine-ok"


def test_generate_slots_converts_clinic_timezone_to_utc() -> None:
    # 09:00-10:00 Asia/Kolkata (UTC+05:30) == 03:30-04:30 UTC
    slots = CppSchedulingEngine.generate_slots(
        target_date=date(2026, 12, 10),
        timezone_name="Asia/Kolkata",
        working_windows=[ScheduleWindow(time(9, 0), time(10, 0))],
        break_windows=[ScheduleWindow(time(9, 30), time(9, 45))],
        existing_appointments=[
            AppointmentRecord(
                starts_at=datetime(2026, 12, 10, 3, 30, tzinfo=timezone.utc),
                ends_at=datetime(2026, 12, 10, 3, 45, tzinfo=timezone.utc),
                status="confirmed",
            )
        ],
        slot_minutes=15,
    )
    assert len(slots) == 2
    assert slots[0].starts_at == datetime(2026, 12, 10, 3, 45, tzinfo=timezone.utc)
    assert slots[0].ends_at == datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)
    assert slots[1].starts_at == datetime(2026, 12, 10, 4, 15, tzinfo=timezone.utc)
    assert slots[1].ends_at == datetime(2026, 12, 10, 4, 30, tzinfo=timezone.utc)


def test_conflict_and_transition_map_to_api_error_envelope() -> None:
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.post("/_test/check-conflict")
    def _check_conflict() -> dict[str, bool]:
        CppSchedulingEngine.assert_no_conflict(
            starts_at=datetime(2026, 12, 10, 4, 30, tzinfo=timezone.utc),
            ends_at=datetime(2026, 12, 10, 4, 45, tzinfo=timezone.utc),
            existing_appointments=[
                AppointmentRecord(
                    starts_at=datetime(2026, 12, 10, 4, 30, tzinfo=timezone.utc),
                    ends_at=datetime(2026, 12, 10, 4, 45, tzinfo=timezone.utc),
                    status="requested",
                )
            ],
        )
        return {"ok": True}

    @test_app.post("/_test/transition/{current_status}/{target_status}")
    def _check_transition(current_status: str, target_status: str) -> dict[str, bool]:
        CppSchedulingEngine.assert_transition_allowed(current_status, target_status)
        return {"allowed": True}

    client = TestClient(test_app)

    conflict_resp = client.post("/_test/check-conflict")
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["error"]["code"] == "APPOINTMENT_CONFLICT"

    ok_transition = client.post("/_test/transition/requested/confirmed")
    assert ok_transition.status_code == 200
    assert ok_transition.json() == {"allowed": True}

    bad_transition = client.post("/_test/transition/cancelled/confirmed")
    assert bad_transition.status_code == 409
    assert bad_transition.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


def test_invalid_slot_minutes_raises_422_domain_error() -> None:
    with pytest.raises(ApiDomainError) as exc_info:
        CppSchedulingEngine.generate_slots(
            target_date=date(2026, 12, 10),
            timezone_name="Asia/Kolkata",
            working_windows=[ScheduleWindow(time(9, 0), time(10, 0))],
            slot_minutes=0,
        )
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "VALIDATION_ERROR"
