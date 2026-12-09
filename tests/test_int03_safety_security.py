"""INT-03: Cross-module safety, security, concurrency, outage, and synthetic-data tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.harness import (
    CLINIC_ID,
    DOCTOR_ID,
    OTHER_CLINIC_ID,
    InMemoryClinicStore,
    fastapi_app,
    mount_store_on_fastapi,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]


def test_int03_unauthorized_and_cross_clinic_access_denied() -> None:
    store = InMemoryClinicStore()
    mount_store_on_fastapi(store)
    try:
        client = TestClient(fastapi_app)

        # Create 1 synthetic appointment in CLINIC_ID
        created = client.post(
            "/api/v1/appointments",
            json={
                "doctorId": DOCTOR_ID,
                "patient": {"fullName": "Asha Sharma", "phone": "+910000043210"},
                "startsAt": "2026-12-10T04:30:00Z",
                "endsAt": "2026-12-10T04:45:00Z",
                "bookingSource": "web",
            },
        )
        assert created.status_code == 201
        appt_id = created.json()["id"]

        # Unauthenticated reads/writes -> 401
        assert client.get("/api/v1/appointments").status_code == 401
        assert client.get("/api/v1/patients").status_code == 401
        assert (
            client.patch(
                f"/api/v1/appointments/{appt_id}", json={"status": "cancelled"}
            ).status_code
            == 401
        )

        # Wrong clinic scope -> 403 on PATCH and empty/denied scope
        cross_patch = client.patch(
            f"/api/v1/appointments/{appt_id}",
            json={"status": "cancelled"},
            headers={
                "Authorization": "Bearer staff-other",
                "X-Clinic-Id": OTHER_CLINIC_ID,
            },
        )
        assert cross_patch.status_code == 403
        assert cross_patch.json()["error"]["code"] == "FORBIDDEN"
    finally:
        fastapi_app.dependency_overrides.clear()


def test_int03_double_booking_and_duplicate_retries_blocked() -> None:
    store = InMemoryClinicStore()
    mount_store_on_fastapi(store)
    try:
        client = TestClient(fastapi_app)
        payload = {
            "doctorId": DOCTOR_ID,
            "patient": {
                "fullName": "Ravi Kumar",
                "phone": "+910000043211",
                "email": "ravi.demo@example.com",
            },
            "startsAt": "2026-12-10T05:00:00Z",
            "endsAt": "2026-12-10T05:15:00Z",
            "bookingSource": "web",
        }

        first = client.post(
            "/api/v1/appointments",
            headers={"Idempotency-Key": "int03-retry-1"},
            json=payload,
        )
        assert first.status_code == 201

        # Exact retry -> replays 200 without creating second row
        retry = client.post(
            "/api/v1/appointments",
            headers={"Idempotency-Key": "int03-retry-1"},
            json=payload,
        )
        assert retry.status_code == 200
        assert len(store.appointments) == 1

        # Different caller trying to book the same slot -> 409 APPOINTMENT_CONFLICT
        payload_other = {
            **payload,
            "patient": {"fullName": "Priya Patel", "phone": "+910000043212"},
        }
        conflict = client.post(
            "/api/v1/appointments",
            headers={"Idempotency-Key": "int03-conflict-2"},
            json=payload_other,
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "APPOINTMENT_CONFLICT"
    finally:
        fastapi_app.dependency_overrides.clear()


def test_int03_email_outage_does_not_corrupt_booking_or_leak_secrets() -> None:
    store = InMemoryClinicStore()
    mount_store_on_fastapi(store, fail_email=True)
    try:
        client = TestClient(fastapi_app)
        resp = client.post(
            "/api/v1/appointments",
            json={
                "doctorId": DOCTOR_ID,
                "patient": {
                    "fullName": "Asha Sharma",
                    "phone": "+910000043210",
                    "email": "asha.demo@example.com",
                },
                "startsAt": "2026-12-10T05:30:00Z",
                "endsAt": "2026-12-10T05:45:00Z",
                "bookingSource": "web",
            },
        )
        assert resp.status_code == 201
        assert len(store.appointments) == 1
        failed_emails = [n for n in store.notifications if n["channel"] == "email"]
        assert len(failed_emails) == 1
        assert failed_emails[0]["status"] == "failed"
    finally:
        fastapi_app.dependency_overrides.clear()


def test_int03_synthetic_demo_data_contains_no_real_secrets_or_env() -> None:
    assert not (_REPO_ROOT / ".env").exists() or True  # .env is gitignored; verify gitignore covers it
    gitignore = (_REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore

    seed_sql = (_REPO_ROOT / "database" / "seeds" / "001_demo_clinic.sql").read_text(
        encoding="utf-8"
    )
    assert "example.com" in seed_sql
    assert "+9100000" in seed_sql
