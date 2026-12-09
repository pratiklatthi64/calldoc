"""Tests for POST /api/v1/appointments booking, idempotency, and concurrency (API-06)."""

from typing import Any

from fastapi.testclient import TestClient

from app.db.repositories import (
    BookingConflictError,
    NotificationRepository,
)
from app.dependencies import (
    get_appointment_repository,
    get_notification_service,
    get_scheduling_repository,
)
from app.main import app
from app.services.notifications import NotificationService
from tests.test_notifications import _FakeEmailSender, _FakeSupabaseForNotifications

_CLINIC_ID = "11111111-1111-4111-8111-111111111111"
_DOCTOR_ID = "22222222-2222-4222-8222-222222222222"
_PATIENT_ID = "44444444-4444-4444-8444-000000000001"


class _FakeSchedulingRepo:
    def __init__(self, existing: list[dict[str, Any]] | None = None) -> None:
        self._existing = existing or []

    def get_doctor_with_clinic(self, doctor_id: str) -> dict[str, Any] | None:
        if doctor_id != _DOCTOR_ID:
            return None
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


class _FakeAppointmentRepo:
    def __init__(self, *, raise_db_conflict: bool = False) -> None:
        self.raise_db_conflict = raise_db_conflict
        self.appointments: list[dict[str, Any]] = []
        self.audits: list[dict[str, Any]] = []

    def get_or_create_patient(
        self, *, clinic_id: str, full_name: str, phone: str, email: str | None
    ) -> dict[str, Any]:
        return {
            "id": _PATIENT_ID,
            "clinic_id": clinic_id,
            "full_name": full_name,
            "phone": phone,
            "email": email,
        }

    def get_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        return next(
            (a for a in self.appointments if a.get("idempotency_key") == key), None
        )

    def create_appointment(self, **kwargs: Any) -> dict[str, Any]:
        if self.raise_db_conflict:
            raise BookingConflictError("Concurrent overlap blocked by DB GIST constraint")
        row = {
            "id": f"55555555-5555-4555-8555-00000000000{len(self.appointments) + 1}",
            "clinic_id": kwargs["clinic_id"],
            "doctor_id": kwargs["doctor_id"],
            "patient_id": kwargs["patient_id"],
            "starts_at": kwargs["starts_at_iso"],
            "ends_at": kwargs["ends_at_iso"],
            "status": kwargs["status"],
            "booking_source": kwargs["booking_source"],
            "idempotency_key": kwargs["idempotency_key"],
            "reason_summary": kwargs["reason_summary"],
            "created_at": "2026-12-09T10:00:00Z",
        }
        self.appointments.append(row)
        return row

    def record_audit_event(self, **kwargs: Any) -> None:
        self.audits.append(kwargs)


def _setup_overrides(
    *,
    existing: list[dict[str, Any]] | None = None,
    raise_db_conflict: bool = False,
    fail_email: bool = False,
) -> tuple[_FakeAppointmentRepo, _FakeEmailSender]:
    appt_repo = _FakeAppointmentRepo(raise_db_conflict=raise_db_conflict)
    email_sender = _FakeEmailSender(should_fail=fail_email)
    notif_repo = NotificationRepository(_FakeSupabaseForNotifications())  # type: ignore[arg-type]
    notifier = NotificationService(repo=notif_repo, email_sender=email_sender)

    app.dependency_overrides[get_scheduling_repository] = lambda: _FakeSchedulingRepo(
        existing=existing
    )
    app.dependency_overrides[get_appointment_repository] = lambda: appt_repo
    app.dependency_overrides[get_notification_service] = lambda: notifier
    return appt_repo, email_sender


def _sample_payload(starts_at: str = "2026-12-10T04:00:00Z", ends_at: str = "2026-12-10T04:15:00Z") -> dict[str, Any]:
    return {
        "doctorId": _DOCTOR_ID,
        "patient": {
            "fullName": "Asha Sharma",
            "phone": "+910000043210",
            "email": "asha.demo@example.com",
        },
        "startsAt": starts_at,
        "endsAt": ends_at,
        "bookingSource": "web",
        "reasonSummary": "Routine checkup",
    }


def test_booking_creates_appointment_sends_notification_and_replays_idempotently() -> None:
    appt_repo, email_sender = _setup_overrides()
    try:
        client = TestClient(app)
        headers = {"Idempotency-Key": "req-book-1"}

        r1 = client.post("/api/v1/appointments", json=_sample_payload(), headers=headers)
        assert r1.status_code == 201
        assert r1.json()["status"] == "confirmed"
        assert len(appt_repo.appointments) == 1
        assert len(appt_repo.audits) == 1
        assert len(email_sender.sent_calls) == 1

        # Exact retry replays 200 without duplicating appointment or email
        r2 = client.post("/api/v1/appointments", json=_sample_payload(), headers=headers)
        assert r2.status_code == 200
        assert r2.json()["id"] == r1.json()["id"]
        assert len(appt_repo.appointments) == 1
        assert len(email_sender.sent_calls) == 1

        # Same key with different slot -> 422 IDEMPOTENCY_KEY_REUSED
        r3 = client.post(
            "/api/v1/appointments",
            json=_sample_payload("2026-12-10T04:15:00Z", "2026-12-10T04:30:00Z"),
            headers=headers,
        )
        assert r3.status_code == 422
        assert r3.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    finally:
        app.dependency_overrides.clear()


def test_booking_rejects_cpp_overlap_and_db_concurrent_conflict_with_409() -> None:
    _setup_overrides(
        existing=[
            {
                "starts_at": "2026-12-10T04:00:00Z",
                "ends_at": "2026-12-10T04:15:00Z",
                "status": "confirmed",
            }
        ]
    )
    try:
        client = TestClient(app)
        r_cpp = client.post("/api/v1/appointments", json=_sample_payload())
        assert r_cpp.status_code == 409
        assert r_cpp.json()["error"]["code"] == "APPOINTMENT_CONFLICT"
    finally:
        app.dependency_overrides.clear()

    _setup_overrides(existing=[], raise_db_conflict=True)
    try:
        client = TestClient(app)
        r_db = client.post("/api/v1/appointments", json=_sample_payload())
        assert r_db.status_code == 409
        assert r_db.json()["error"]["code"] == "APPOINTMENT_CONFLICT"
    finally:
        app.dependency_overrides.clear()


def test_booking_succeeds_even_if_email_provider_fails() -> None:
    appt_repo, _ = _setup_overrides(fail_email=True)
    try:
        client = TestClient(app)
        resp = client.post("/api/v1/appointments", json=_sample_payload())
        assert resp.status_code == 201
        assert len(appt_repo.appointments) == 1
    finally:
        app.dependency_overrides.clear()
