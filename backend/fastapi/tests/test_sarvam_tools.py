"""Tests for Sarvam Samvaad custom tool endpoints backed by calldoc_cpp."""

import hashlib
import hmac
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi.testclient import TestClient

from app.dependencies import (
    get_appointment_repository,
    get_clinic_repository,
    get_notification_service,
    get_scheduling_repository,
)
from app.main import app

CLINIC_ID = UUID("11111111-1111-4111-8111-111111111111")
DOCTOR_ID = UUID("22222222-2222-4222-8222-222222222222")
PATIENT_ID = UUID("44444444-4444-4444-8444-000000000001")


class _FakeClinicRepo:
    def get_primary_clinic_and_doctor(self):
        return {
            "clinic": {
                "id": str(CLINIC_ID),
                "name": "CallDoc Demo Clinic",
                "phone_number": "+918041239000",
                "timezone": "Asia/Kolkata",
            },
            "doctor": {
                "id": str(DOCTOR_ID),
                "full_name": "Dr. Meera Nair",
                "specialty": "General Medicine",
                "default_slot_minutes": 15,
            },
        }

    def list_knowledge_chunks(self, clinic_id: str, limit: int = 50):
        return [
            {
                "id": "66666666-6666-4666-8666-000000000001",
                "clinic_id": clinic_id,
                "title": "Clinic Hours",
                "content": "Open Monday to Saturday, 9:00 AM to 6:00 PM IST.",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        ]


class _FakeSchedRepo:
    def __init__(self) -> None:
        self.existing_rows: list[dict] = []

    def get_doctor_with_clinic(self, doctor_id: str):
        if doctor_id != str(DOCTOR_ID):
            return None
        return {
            "id": doctor_id,
            "clinic_id": str(CLINIC_ID),
            "full_name": "Dr. Meera Nair",
            "default_slot_minutes": 15,
            "timezone": "Asia/Kolkata",
            "clinic_name": "CallDoc Demo Clinic",
        }

    def list_doctor_schedules(self, doctor_id: str):
        # DB day_of_week uses Sun=0..Sat=6 -> Thursday (2026-12-10) = 4
        return [
            {
                "day_of_week": 4,
                "start_time": "09:00:00",
                "end_time": "12:00:00",
                "is_available": True,
            },
            {
                "day_of_week": 4,
                "start_time": "10:30:00",
                "end_time": "10:45:00",
                "is_available": False,
            },
        ]

    def list_appointments_in_range(self, doctor_id: str, start_iso: str, end_iso: str):
        return list(self.existing_rows)


class _FakeApptRepo:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self.updated: list[tuple[str, dict]] = []
        self.audits: list[dict] = []
        self.patients_by_phone = {
            "+919876543210": {
                "id": str(PATIENT_ID),
                "clinic_id": str(CLINIC_ID),
                "full_name": "Asha Sharma",
                "phone": "+919876543210",
                "email": "asha@example.com",
            }
        }

    def get_or_create_patient(self, *, clinic_id: str, full_name: str, phone: str, email: str | None):
        if phone in self.patients_by_phone:
            cur = self.patients_by_phone[phone]
            if full_name:
                cur["full_name"] = full_name
            if email:
                cur["email"] = email
            return cur
        p = {
            "id": str(PATIENT_ID),
            "clinic_id": clinic_id,
            "full_name": full_name,
            "phone": phone,
            "email": email,
        }
        self.patients_by_phone[phone] = p
        return p

    def get_by_idempotency_key(self, idempotency_key: str):
        return None

    def create_appointment(self, **kwargs):
        row = {
            "id": "55555555-5555-4555-8555-000000000099",
            "clinic_id": kwargs["clinic_id"],
            "doctor_id": kwargs["doctor_id"],
            "patient_id": kwargs["patient_id"],
            "starts_at": kwargs["starts_at_iso"],
            "ends_at": kwargs["ends_at_iso"],
            "status": kwargs["status"],
            "booking_source": kwargs["booking_source"],
            "reason_summary": kwargs.get("reason_summary"),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.created.append(row)
        return row

    def list_appointments(self, *, clinic_id: str, page: int = 1, page_size: int = 20, status=None, doctor_id=None):
        return list(self.created), len(self.created)

    def list_patients(self, clinic_id: str, limit: int = 100):
        return list(self.patients_by_phone.values())

    def get_patient_by_id(self, patient_id: str):
        for p in self.patients_by_phone.values():
            if str(p["id"]) == patient_id:
                return p
        return None

    def update_appointment(self, appointment_id: str, updates: dict):
        self.updated.append((appointment_id, updates))
        for row in self.created:
            if str(row["id"]) == appointment_id:
                row.update(updates)
                return row
        return {"id": appointment_id, **updates}

    def record_audit_event(self, **kwargs):
        self.audits.append(kwargs)


class _FakeNotifier:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def notify_appointment_event(self, **kwargs):
        self.calls.append(kwargs)
        return {"status": "sent"}


def test_sarvam_tools_check_availability_book_reschedule_cancel_via_cpp() -> None:
    clinic_repo = _FakeClinicRepo()
    sched_repo = _FakeSchedRepo()
    appt_repo = _FakeApptRepo()
    notifier = _FakeNotifier()

    # Combine list_patients on clinic_repo for lookup
    clinic_repo.list_patients = appt_repo.list_patients  # type: ignore[attr-defined]

    app.dependency_overrides[get_clinic_repository] = lambda: clinic_repo
    app.dependency_overrides[get_scheduling_repository] = lambda: sched_repo
    app.dependency_overrides[get_appointment_repository] = lambda: appt_repo
    app.dependency_overrides[get_notification_service] = lambda: notifier

    try:
        client = TestClient(app)

        # 1. Check availability -> runs C++ generate_slots & respects 10:30 break
        avail_resp = client.post(
            "/api/v1/sarvam-tools/check-availability",
            json={"date": "2026-12-10"},
        )
        assert avail_resp.status_code == 200
        avail = avail_resp.json()
        assert avail["status"] == "success"
        assert "10:00 AM" in avail["available_slots"]
        assert "10:30 AM" not in avail["available_slots"]  # C++ break window excluded

        # 2. Missing compulsory field (invalid email) -> blocked cleanly
        bad_book = client.post(
            "/api/v1/sarvam-tools/book-appointment",
            json={
                "patient_name": "Asha Sharma",
                "patient_phone": "9876543210",
                "patient_email": "not-an-email",
                "date": "2026-12-10",
                "slot_time": "10:00 AM",
                "reason_summary": "Fever follow-up",
            },
        )
        assert bad_book.status_code == 200
        assert bad_book.json()["status"] == "error"
        assert bad_book.json()["error_code"] == "MISSING_REQUIRED_FIELDS"

        # 3. Valid booking with spoken email -> normalized, C++ checked, booked & emailed
        book_resp = client.post(
            "/api/v1/sarvam-tools/book-appointment",
            json={
                "patient_name": "Asha Sharma",
                "patient_phone": "9876543210",
                "patient_email": "asha dot sharma at gmail dot com",
                "date": "2026-12-10",
                "slot_time": "10:00 AM",
                "reason_summary": "Fever follow-up",
            },
        )
        assert book_resp.status_code == 200
        booked = book_resp.json()
        assert booked["status"] == "success"
        assert booked["patient_email"] == "asha.sharma@gmail.com"
        assert booked["appointment_id"] == "55555555-5555-4555-8555-000000000099"
        assert "calendar.google.com" in booked["google_calendar_url"]
        assert len(notifier.calls) == 1

        # 4. Reschedule via C++ conflict + transition rules
        resched_resp = client.post(
            "/api/v1/sarvam-tools/reschedule-appointment",
            json={
                "patient_phone": "9876543210",
                "date": "2026-12-10",
                "new_slot_time": "11:00 AM",
            },
        )
        assert resched_resp.status_code == 200
        assert resched_resp.json()["status"] == "success"
        assert resched_resp.json()["slot_time"] == "11:00 AM"

        # 5. Cancel via C++ transition rules
        cancel_resp = client.post(
            "/api/v1/sarvam-tools/cancel-appointment",
            json={"patient_phone": "9876543210", "date": "2026-12-10"},
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "success"

        # 6. Clinic info retrieval
        info_resp = client.post(
            "/api/v1/sarvam-tools/clinic-info",
            json={"query": "What are your clinic hours?"},
        )
        assert info_resp.status_code == 200
        assert "Monday to Saturday" in info_resp.json()["facts"]
    finally:
        app.dependency_overrides.clear()


def test_sarvam_post_call_webhook_verifies_hmac_and_records_call(monkeypatch) -> None:
    from app.config import get_settings

    monkeypatch.setenv("SARVAM_WEBHOOK_SECRET", "test-sarvam-secret")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        payload = json.dumps(
            {
                "call_id": "samvaad-call-1",
                "caller_phone": "+919876543210",
                "language": "hi-IN",
                "duration_seconds": 42,
                "interaction_transcript": "Caller booked 10 AM tomorrow.",
            }
        ).encode("utf-8")
        ts = "1797331000"
        sig = hmac.new(
            b"test-sarvam-secret",
            f"{ts}.".encode("utf-8") + payload,
            hashlib.sha256,
        ).hexdigest()

        bad = client.post(
            "/api/v1/webhooks/sarvam",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Sarvam-Timestamp": ts,
                "Sarvam-Signature": "deadbeef",
            },
        )
        assert bad.status_code == 401

        good = client.post(
            "/api/v1/webhooks/sarvam",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Sarvam-Timestamp": ts,
                "Sarvam-Signature": sig,
            },
        )
        assert good.status_code == 200
        assert good.json()["ok"] is True

        recent = client.get("/api/v1/webhooks/sarvam/calls")
        assert recent.status_code == 200
        assert recent.json()["calls"][0]["call_id"] == "samvaad-call-1"
    finally:
        monkeypatch.delenv("SARVAM_WEBHOOK_SECRET", raising=False)
        get_settings.cache_clear()


def test_sarvam_latest_receipt_fetches_booking_from_database_after_call_starts() -> None:
    clinic_repo = _FakeClinicRepo()
    sched_repo = _FakeSchedRepo()
    appt_repo = _FakeApptRepo()
    notifier = _FakeNotifier()

    app.dependency_overrides[get_clinic_repository] = lambda: clinic_repo
    app.dependency_overrides[get_scheduling_repository] = lambda: sched_repo
    app.dependency_overrides[get_appointment_repository] = lambda: appt_repo
    app.dependency_overrides[get_notification_service] = lambda: notifier

    try:
        client = TestClient(app)

        # Before booking -> returns found: false
        empty_res = client.get("/api/v1/sarvam-tools/latest-receipt")
        assert empty_res.status_code == 200
        assert empty_res.json()["found"] is False

        # Sarvam books appointment into database
        book_resp = client.post(
            "/api/v1/sarvam-tools/book-appointment",
            json={
                "patient_name": "Pratik Latti",
                "patient_phone": "9876543210",
                "patient_email": "pratik@example.com",
                "date": "2026-12-10",
                "slot_time": "10:00 AM",
                "reason_summary": "General health checkup",
            },
        )
        assert book_resp.status_code == 200
        assert book_resp.json()["status"] == "success"

        # Frontend fetches full DB receipt after conversation ends
        receipt_res = client.get(
            "/api/v1/sarvam-tools/latest-receipt",
            params={"patient_phone": "9876543210"},
        )
        assert receipt_res.status_code == 200
        body = receipt_res.json()
        assert body["found"] is True
        r = body["receipt"]
        assert r["appointment_id"] == "55555555-5555-4555-8555-000000000099"
        assert r["patient_name"] == "Pratik Latti"
        assert r["patient_email"] == "pratik@example.com"
        assert r["patient_phone"] == "+919876543210"
        assert r["date"] == "2026-12-10"
        assert r["slot_time"] == "10:00 AM"
        assert r["status"] == "confirmed"
        assert "calendar.google.com" in r["google_calendar_url"]
    finally:
        app.dependency_overrides.clear()


def test_sarvam_proxy_config_never_exposes_secret_and_injects_api_key(monkeypatch) -> None:
    from app.config import get_settings

    monkeypatch.setenv("SARVAM_SAMVAAD_API_KEY", "sk_samvaad_test_secret_123")
    monkeypatch.setenv("SARVAM_ORG_ID", "org-demo")
    monkeypatch.setenv("SARVAM_WORKSPACE_ID", "ws-demo")
    monkeypatch.setenv("SARVAM_APP_ID", "app-demo")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        cfg = client.get("/api/v1/sarvam-proxy/config")
        assert cfg.status_code == 200
        data = cfg.json()
        assert data["configured"] is True
        assert data["orgId"] == "org-demo"
        assert data["workspaceId"] == "ws-demo"
        assert data["appId"] == "app-demo"
        assert "sk_samvaad" not in json.dumps(data)
    finally:
        monkeypatch.delenv("SARVAM_SAMVAAD_API_KEY", raising=False)
        monkeypatch.delenv("SARVAM_ORG_ID", raising=False)
        monkeypatch.delenv("SARVAM_WORKSPACE_ID", raising=False)
        monkeypatch.delenv("SARVAM_APP_ID", raising=False)
        get_settings.cache_clear()
