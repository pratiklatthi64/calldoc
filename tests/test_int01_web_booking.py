"""INT-01: End-to-end web booking flow across FastAPI, C++ bridge, store, and notifications."""

from fastapi.testclient import TestClient

from tests.harness import (
    CLINIC_ID,
    DOCTOR_ID,
    InMemoryClinicStore,
    fastapi_app,
    mount_store_on_fastapi,
)


def test_int01_end_to_end_web_booking_updates_dashboard_and_notifications() -> None:
    store = InMemoryClinicStore()
    email_sender = mount_store_on_fastapi(store)
    try:
        client = TestClient(fastapi_app)

        # 1. Frontend bootstraps clinic & doctor context
        ctx = client.get("/api/v1/clinic-context")
        assert ctx.status_code == 200
        assert ctx.json()["doctorId"] == DOCTOR_ID

        # 2. Patient checks open availability for Thu 2026-12-10
        avail_before = client.get(
            f"/api/v1/availability?doctorId={DOCTOR_ID}&date=2026-12-10"
        )
        assert avail_before.status_code == 200
        slots_before = avail_before.json()["slots"]
        assert len(slots_before) > 0
        chosen = slots_before[0]

        # 3. Patient books via web booking flow with Idempotency-Key
        booked = client.post(
            "/api/v1/appointments",
            headers={"Idempotency-Key": "int01-web-1"},
            json={
                "doctorId": DOCTOR_ID,
                "patient": {
                    "fullName": "Asha Sharma",
                    "phone": "+910000043210",
                    "email": "asha.demo@example.com",
                },
                "startsAt": chosen["startsAt"],
                "endsAt": chosen["endsAt"],
                "bookingSource": "web",
                "reasonSummary": "Routine checkup",
            },
        )
        assert booked.status_code == 201
        appt_id = booked.json()["id"]

        # 4. Booked slot is no longer offered in availability
        avail_after = client.get(
            f"/api/v1/availability?doctorId={DOCTOR_ID}&date=2026-12-10"
        )
        assert chosen not in avail_after.json()["slots"]

        # 5. Doctor dashboard reads the new appointment and patient record
        dash = client.get(
            "/api/v1/appointments",
            headers={
                "Authorization": "Bearer staff-demo",
                "X-Clinic-Id": CLINIC_ID,
            },
        )
        assert dash.status_code == 200
        assert any(a["id"] == appt_id for a in dash.json()["data"])

        # 6. Email + Dashboard notifications and audit event recorded
        assert len(email_sender.sent) == 1
        assert email_sender.sent[0]["to"] == "asha.demo@example.com"
        channels = {n["channel"] for n in store.notifications}
        assert channels == {"dashboard", "email"}
        assert store.audits[0]["action"] == "appointment_created"
    finally:
        fastapi_app.dependency_overrides.clear()
