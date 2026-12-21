"""Tests for PATCH and GET /api/v1/appointments (API-07)."""

from typing import Any

from fastapi.testclient import TestClient

from app.db.repositories import BookingConflictError, NotificationRepository
from app.dependencies import (
    get_appointment_repository,
    get_notification_service,
    get_scheduling_repository,
)
from app.main import app
from app.services.notifications import NotificationService
from tests.test_notifications import _FakeEmailSender, _FakeSupabaseForNotifications

_CLINIC_ID = "11111111-1111-4111-8111-111111111111"
_OTHER_CLINIC_ID = "99999999-9999-4999-8999-999999999999"
_DOCTOR_ID = "22222222-2222-4222-8222-222222222222"
_PATIENT_ID = "44444444-4444-4444-8444-000000000001"
_APPT_ID = "55555555-5555-4555-8555-000000000001"


class _FakeSchedulingRepoForPatch:
    def __init__(self, existing: list[dict[str, Any]] | None = None) -> None:
        self._existing = existing or []

    def get_doctor_with_clinic(self, _doctor_id: str) -> dict[str, Any]:
        return {
            "id": _DOCTOR_ID,
            "clinic_id": _CLINIC_ID,
            "full_name": "Dr. Meera Nair",
            "clinic_name": "CallDoc Demo Clinic",
            "timezone": "Asia/Kolkata",
            "default_slot_minutes": 15,
            "is_active": True,
        }

    def list_doctor_schedules(self, _doctor_id: str) -> list[dict[str, Any]]:
        return [
            {
                "day_of_week": 4,
                "start_time": "09:00",
                "end_time": "12:00",
                "is_available": True,
            }
        ]

    def list_appointments_in_range(
        self, _doctor_id: str, _s: str, _e: str
    ) -> list[dict[str, Any]]:
        return self._existing


class _FakeAppointmentRepoForPatch:
    def __init__(
        self,
        initial_status: str = "confirmed",
        raise_db_conflict: bool = False,
    ) -> None:
        self.raise_db_conflict = raise_db_conflict
        self.row: dict[str, Any] = {
            "id": _APPT_ID,
            "clinic_id": _CLINIC_ID,
            "doctor_id": _DOCTOR_ID,
            "patient_id": _PATIENT_ID,
            "starts_at": "2026-12-10T04:00:00Z",
            "ends_at": "2026-12-10T04:15:00Z",
            "status": initial_status,
            "booking_source": "web",
            "reason_summary": "Routine checkup",
            "created_at": "2026-12-09T10:00:00Z",
        }
        self.audits: list[dict[str, Any]] = []

    def get_appointment_by_id(self, appointment_id: str) -> dict[str, Any] | None:
        return self.row if appointment_id == _APPT_ID else None

    def get_patient_by_id(self, _patient_id: str) -> dict[str, Any]:
        return {
            "id": _PATIENT_ID,
            "clinic_id": _CLINIC_ID,
            "full_name": "Asha Sharma",
            "phone": "+910000043210",
            "email": "asha.demo@example.com",
        }

    def list_appointments(
        self, *, clinic_id: str, page: int, page_size: int, status: str | None, doctor_id: str | None
    ) -> tuple[list[dict[str, Any]], int]:
        if clinic_id != _CLINIC_ID:
            return [], 0
        if status and self.row["status"] != status:
            return [], 0
        return [self.row], 1

    def update_appointment(
        self, _appointment_id: str, updates: dict[str, Any]
    ) -> dict[str, Any]:
        if self.raise_db_conflict:
            raise BookingConflictError("Concurrent overlap blocked by DB")
        self.row = {**self.row, **updates}
        return self.row

    def record_audit_event(self, **kwargs: Any) -> None:
        self.audits.append(kwargs)


def _setup(
    *,
    initial_status: str = "confirmed",
    existing_other: list[dict[str, Any]] | None = None,
    raise_db_conflict: bool = False,
) -> tuple[_FakeAppointmentRepoForPatch, _FakeEmailSender]:
    appt_repo = _FakeAppointmentRepoForPatch(
        initial_status=initial_status, raise_db_conflict=raise_db_conflict
    )
    email_sender = _FakeEmailSender()
    notifier = NotificationService(
        repo=NotificationRepository(_FakeSupabaseForNotifications()),  # type: ignore[arg-type]
        email_sender=email_sender,
    )
    app.dependency_overrides[get_scheduling_repository] = lambda: _FakeSchedulingRepoForPatch(
        existing=existing_other
    )
    app.dependency_overrides[get_appointment_repository] = lambda: appt_repo
    app.dependency_overrides[get_notification_service] = lambda: notifier
    return appt_repo, email_sender


_STAFF_HEADERS = {
    "Authorization": "Bearer staff-demo-token",
    "X-Clinic-Id": _CLINIC_ID,
}


def test_cancel_appointment_succeeds_and_audits() -> None:
    appt_repo, email_sender = _setup(initial_status="confirmed")
    try:
        client = TestClient(app)
        resp = client.patch(
            f"/api/v1/appointments/{_APPT_ID}",
            json={"status": "cancelled"},
            headers=_STAFF_HEADERS,
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"
        assert appt_repo.audits[0]["action"] == "appointment_cancelled"
        assert len(email_sender.sent_calls) == 1
        assert "cancelled" in email_sender.sent_calls[0]["subject"].lower()
    finally:
        app.dependency_overrides.clear()


def test_invalid_lifecycle_transition_returns_409() -> None:
    _setup(initial_status="cancelled")
    try:
        client = TestClient(app)
        resp = client.patch(
            f"/api/v1/appointments/{_APPT_ID}",
            json={"status": "confirmed"},
            headers=_STAFF_HEADERS,
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "INVALID_STATE_TRANSITION"
    finally:
        app.dependency_overrides.clear()


def test_reschedule_appointment_and_conflict_handling() -> None:
    appt_repo, email_sender = _setup(
        initial_status="confirmed",
        existing_other=[
            {
                "id": "55555555-5555-4555-8555-000000000099",
                "starts_at": "2026-12-10T04:30:00Z",
                "ends_at": "2026-12-10T04:45:00Z",
                "status": "confirmed",
            }
        ],
    )
    try:
        client = TestClient(app)
        # Moving to 04:30-04:45 conflicts with appt 99 -> 409
        r_conflict = client.patch(
            f"/api/v1/appointments/{_APPT_ID}",
            json={
                "startsAt": "2026-12-10T04:30:00Z",
                "endsAt": "2026-12-10T04:45:00Z",
            },
            headers=_STAFF_HEADERS,
        )
        assert r_conflict.status_code == 409
        assert r_conflict.json()["error"]["code"] == "APPOINTMENT_CONFLICT"

        # Moving to open 05:00-05:15 succeeds -> 200
        r_ok = client.patch(
            f"/api/v1/appointments/{_APPT_ID}",
            json={
                "startsAt": "2026-12-10T05:00:00Z",
                "endsAt": "2026-12-10T05:15:00Z",
            },
            headers=_STAFF_HEADERS,
        )
        assert r_ok.status_code == 200
        assert appt_repo.audits[0]["action"] == "appointment_rescheduled"
        assert len(email_sender.sent_calls) == 1
    finally:
        app.dependency_overrides.clear()


def test_auth_clinic_scope_and_list_appointments() -> None:
    _setup(initial_status="confirmed")
    try:
        client = TestClient(app)

        # Missing auth -> 401
        r_unauth = client.get("/api/v1/appointments")
        assert r_unauth.status_code == 401

        # Cross-clinic PATCH -> 403
        r_forbidden = client.patch(
            f"/api/v1/appointments/{_APPT_ID}",
            json={"status": "cancelled"},
            headers={
                "Authorization": "Bearer staff-token",
                "X-Clinic-Id": _OTHER_CLINIC_ID,
            },
        )
        assert r_forbidden.status_code == 403

        # Unknown ID -> 404
        r_missing = client.patch(
            "/api/v1/appointments/00000000-0000-4000-8000-000000000000",
            json={"status": "cancelled"},
            headers=_STAFF_HEADERS,
        )
        assert r_missing.status_code == 404

        # Authorized list -> 200 paginated
        r_list = client.get("/api/v1/appointments", headers=_STAFF_HEADERS)
        assert r_list.status_code == 200
        body = r_list.json()
        assert len(body["data"]) == 1
        assert body["pagination"]["totalItems"] == 1
    finally:
        app.dependency_overrides.clear()
