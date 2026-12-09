"""Tests for GET /api/v1/availability endpoint (API-05)."""

from typing import Any

from fastapi.testclient import TestClient

from app.dependencies import get_scheduling_repository
from app.main import app

_CLINIC_ID = "11111111-1111-4111-8111-111111111111"
_DOCTOR_ID = "22222222-2222-4222-8222-222222222222"


class _FakeSchedulingRepo:
    def __init__(self, *, doctor_exists: bool = True) -> None:
        self.doctor_exists = doctor_exists

    def get_doctor_with_clinic(self, doctor_id: str) -> dict[str, Any] | None:
        if not self.doctor_exists or doctor_id != _DOCTOR_ID:
            return None
        return {
            "id": _DOCTOR_ID,
            "clinic_id": _CLINIC_ID,
            "clinic_name": "CallDoc Demo Clinic",
            "timezone": "Asia/Kolkata",
            "default_slot_minutes": 15,
            "is_active": True,
        }

    def list_doctor_schedules(self, _doctor_id: str) -> list[dict[str, Any]]:
        # Thursday (day_of_week=4): 09:00-10:00 open, 09:30-09:45 break
        return [
            {
                "day_of_week": 4,
                "start_time": "09:00",
                "end_time": "10:00",
                "is_available": True,
            },
            {
                "day_of_week": 4,
                "start_time": "09:30",
                "end_time": "09:45",
                "is_available": False,
            },
        ]

    def list_appointments_in_range(
        self, _doctor_id: str, _start_iso: str, _end_iso: str
    ) -> list[dict[str, Any]]:
        # 09:00-09:15 IST == 03:30-03:45 UTC already confirmed
        return [
            {
                "id": "55555555-5555-4555-8555-000000000001",
                "starts_at": "2026-12-10T03:30:00Z",
                "ends_at": "2026-12-10T03:45:00Z",
                "status": "confirmed",
            }
        ]


def _override_deps(doctor_exists: bool = True) -> None:
    app.dependency_overrides[get_scheduling_repository] = lambda: _FakeSchedulingRepo(
        doctor_exists=doctor_exists
    )


def test_availability_returns_expected_slots_excluding_breaks_and_bookings() -> None:
    _override_deps(doctor_exists=True)
    try:
        client = TestClient(app)
        resp = client.get(
            f"/api/v1/availability?doctorId={_DOCTOR_ID}&date=2026-12-10"
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["clinicId"] == _CLINIC_ID
        assert body["doctorId"] == _DOCTOR_ID
        assert body["timezone"] == "Asia/Kolkata"
        assert body["slotMinutes"] == 15
        # 09:00-09:15 booked, 09:30-09:45 break -> leaves 09:15-09:30 & 09:45-10:00 IST
        assert len(body["slots"]) == 2
        assert body["slots"][0]["startsAt"] == "2026-12-10T03:45:00Z"
        assert body["slots"][1]["startsAt"] == "2026-12-10T04:15:00Z"
    finally:
        app.dependency_overrides.clear()


def test_availability_returns_empty_slots_on_off_day() -> None:
    _override_deps(doctor_exists=True)
    try:
        client = TestClient(app)
        # 2026-12-13 is Sunday (day_of_week=0, no schedules)
        resp = client.get(
            f"/api/v1/availability?doctorId={_DOCTOR_ID}&date=2026-12-13"
        )
        assert resp.status_code == 200
        assert resp.json()["slots"] == []
    finally:
        app.dependency_overrides.clear()


def test_availability_invalid_params_and_missing_doctor() -> None:
    _override_deps(doctor_exists=False)
    try:
        client = TestClient(app)

        bad_date = client.get(
            f"/api/v1/availability?doctorId={_DOCTOR_ID}&date=not-a-date"
        )
        assert bad_date.status_code == 422
        assert bad_date.json()["error"]["code"] == "VALIDATION_ERROR"

        missing_doc = client.get(
            f"/api/v1/availability?doctorId={_DOCTOR_ID}&date=2026-12-10"
        )
        assert missing_doc.status_code == 404
        assert missing_doc.json()["error"]["code"] == "NOT_FOUND"
    finally:
        app.dependency_overrides.clear()
