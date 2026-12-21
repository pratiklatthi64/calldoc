"""Tests for AI-04 secured FastApiClinicBackend tools and LangGraph integration."""

import json

import httpx

from app.graph import ReceptionSessionRunner
from app.tools.fastapi_tools import FastApiClinicBackend
from app.tools.mock_tools import (
    AvailabilityInput,
    BookAppointmentInput,
    CancelAppointmentInput,
    ClinicInfoInput,
)

_CLINIC_ID = "11111111-1111-4111-8111-111111111111"
_DOCTOR_ID = "22222222-2222-4222-8222-222222222222"


def test_fastapi_tools_end_to_end_via_mock_transport() -> None:
    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/availability":
            return httpx.Response(
                200,
                json={
                    "clinicId": _CLINIC_ID,
                    "doctorId": _DOCTOR_ID,
                    "date": "2026-12-10",
                    "timezone": "Asia/Kolkata",
                    "slotMinutes": 15,
                    "slots": [
                        {
                            "startsAt": "2026-12-10T04:30:00Z",
                            "endsAt": "2026-12-10T04:45:00Z",
                        }
                    ],
                },
            )
        if request.url.path == "/api/v1/appointments" and request.method == "POST":
            seen_auth.append(request.headers.get("Authorization", ""))
            assert request.headers.get("Idempotency-Key")
            assert request.headers.get("X-Clinic-Id") == _CLINIC_ID
            body = json.loads(request.content.decode("utf-8"))
            assert body["bookingSource"] == "voice"
            return httpx.Response(
                201,
                json={
                    "id": "55555555-5555-4555-8555-000000000099",
                    "clinicId": _CLINIC_ID,
                    "doctorId": _DOCTOR_ID,
                    "patientId": "44444444-4444-4444-8444-000000000001",
                    "startsAt": "2026-12-10T04:30:00Z",
                    "endsAt": "2026-12-10T04:45:00Z",
                    "status": "confirmed",
                    "bookingSource": "voice",
                    "createdAt": "2026-12-09T10:00:00Z",
                },
            )
        if request.url.path == "/api/v1/appointments" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "55555555-5555-4555-8555-000000000099",
                            "startsAt": "2026-12-10T04:30:00Z",
                            "status": "confirmed",
                        }
                    ]
                },
            )
        if request.url.path.startswith("/api/v1/appointments/") and request.method == "PATCH":
            return httpx.Response(
                200,
                json={
                    "id": "55555555-5555-4555-8555-000000000099",
                    "status": "cancelled",
                },
            )
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "Missing"}})

    backend = FastApiClinicBackend(
        base_url="http://test-api",
        clinic_id=_CLINIC_ID,
        doctor_id=_DOCTOR_ID,
        agent_token="agent-secret-token",
        transport=httpx.MockTransport(handler),
    )

    avail = backend.check_availability(AvailabilityInput(date="2026-12-10"))
    assert avail["ok"] is True
    assert avail["slots"] == ["10:00 AM"]

    runner = ReceptionSessionRunner(backend=backend)  # type: ignore[arg-type]
    t1 = runner.handle_turn(
        session_id="ai04-1",
        user_text="Book appointment on 2026-12-10 at 10:00 AM. My name is Asha Sharma, 9876543210",
    )
    assert t1.pending_confirmation is True
    t2 = runner.handle_turn(session_id="ai04-1", user_text="yes")
    assert "confirmed" in t2.reply_text.lower()
    assert seen_auth == ["Bearer agent-secret-token"]

    cancel_res = backend.cancel_appointment(
        CancelAppointmentInput(patient_phone="9876543210", date="2026-12-10")
    )
    assert cancel_res["ok"] is True


def test_fastapi_tools_surfaces_409_conflict_and_timeout_honestly() -> None:
    def conflict_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={
                "error": {
                    "code": "APPOINTMENT_CONFLICT",
                    "message": "Slot already taken",
                }
            },
        )

    backend = FastApiClinicBackend(
        base_url="http://test-api",
        clinic_id=_CLINIC_ID,
        doctor_id=_DOCTOR_ID,
        agent_token="agent-secret-token",
        transport=httpx.MockTransport(conflict_handler),
    )
    res = backend.book_appointment(
        BookAppointmentInput(
            patient_name="Asha Sharma",
            patient_phone="9876543210",
            date="2026-12-10",
            slot_time="10:00 AM",
        )
    )
    assert res["ok"] is False
    assert res["error_code"] == "APPOINTMENT_CONFLICT"

    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out")

    timeout_backend = FastApiClinicBackend(
        base_url="http://test-api",
        clinic_id=_CLINIC_ID,
        doctor_id=_DOCTOR_ID,
        agent_token="agent-secret-token",
        transport=httpx.MockTransport(timeout_handler),
    )
    t_res = timeout_backend.check_availability(AvailabilityInput(date="2026-12-10"))
    assert t_res["ok"] is False
    assert "timed out" in t_res["message"].lower()


def test_fastapi_tools_searches_live_knowledge_chunks_and_clinic_context() -> None:
    def kb_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/knowledge/chunks":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "66666666-6666-4666-8666-000000000001",
                        "clinicId": _CLINIC_ID,
                        "title": "Clinic Hours",
                        "content": "Open Monday to Saturday 9 AM to 6 PM.",
                        "createdAt": "2026-12-08T00:00:00Z",
                    }
                ],
            )
        if request.url.path == "/api/v1/clinic-context":
            return httpx.Response(
                200,
                json={
                    "clinicId": _CLINIC_ID,
                    "clinicName": "CallDoc Demo Clinic",
                    "clinicPhone": "+918041239000",
                    "timezone": "Asia/Kolkata",
                    "doctorId": _DOCTOR_ID,
                    "doctorName": "Dr. Meera Nair",
                    "specialty": "General Medicine",
                    "slotMinutes": 15,
                },
            )
        return httpx.Response(404)

    backend = FastApiClinicBackend(
        base_url="http://test-api",
        clinic_id=_CLINIC_ID,
        doctor_id=_DOCTOR_ID,
        agent_token="agent-secret-token",
        transport=httpx.MockTransport(kb_handler),
    )
    hours_res = backend.search_clinic_info(
        ClinicInfoInput(query="What are your clinic hours?")
    )
    assert hours_res["ok"] is True
    assert "9 AM to 6 PM" in hours_res["answer"]

    doc_res = backend.search_clinic_info(
        ClinicInfoInput(query="Who is the doctor at CallDoc?")
    )
    assert doc_res["ok"] is True
    assert "Dr. Meera Nair" in doc_res["answer"]
