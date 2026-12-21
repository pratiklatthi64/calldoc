"""Tests for clinic-context and clinic-scoped patients endpoints (UI-03 / UI-04)."""

from typing import Any

from fastapi.testclient import TestClient

from app.dependencies import get_clinic_repository
from app.main import app

_CLINIC_ID = "11111111-1111-4111-8111-111111111111"
_DOCTOR_ID = "22222222-2222-4222-8222-222222222222"


class _FakeClinicRepo:
    def get_primary_clinic_and_doctor(self) -> dict[str, Any]:
        return {
            "clinic": {
                "id": _CLINIC_ID,
                "name": "CallDoc Demo Clinic",
                "phone_number": "+918041239000",
                "timezone": "Asia/Kolkata",
            },
            "doctor": {
                "id": _DOCTOR_ID,
                "clinic_id": _CLINIC_ID,
                "full_name": "Dr. Meera Nair",
                "specialty": "General Medicine",
                "default_slot_minutes": 15,
                "is_active": True,
            },
        }

    def list_patients(self, clinic_id: str, limit: int = 100) -> list[dict[str, Any]]:
        if clinic_id != _CLINIC_ID:
            return []
        return [
            {
                "id": "44444444-4444-4444-8444-000000000001",
                "clinic_id": _CLINIC_ID,
                "full_name": "Asha Sharma",
                "phone": "+910000043210",
                "email": "asha.demo@example.com",
                "created_at": "2026-12-01T09:00:00Z",
            }
        ]

    def list_knowledge_chunks(
        self, clinic_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        if clinic_id != _CLINIC_ID:
            return []
        return [
            {
                "id": "66666666-6666-4666-8666-000000000001",
                "clinic_id": _CLINIC_ID,
                "title": "Clinic Hours",
                "content": "The clinic is open Monday to Saturday from 9:00 AM to 6:00 PM.",
                "created_at": "2026-12-08T00:00:00Z",
            }
        ]


def test_clinic_context_and_patients_endpoints() -> None:
    app.dependency_overrides[get_clinic_repository] = lambda: _FakeClinicRepo()
    try:
        client = TestClient(app)

        ctx = client.get("/api/v1/clinic-context")
        assert ctx.status_code == 200
        assert ctx.json()["doctorId"] == _DOCTOR_ID
        assert ctx.json()["timezone"] == "Asia/Kolkata"

        # Unauthenticated patients request -> 401
        unauth = client.get("/api/v1/patients")
        assert unauth.status_code == 401

        # Authenticated patients request -> 200
        pts = client.get(
            "/api/v1/patients",
            headers={
                "Authorization": "Bearer staff-demo-token",
                "X-Clinic-Id": _CLINIC_ID,
            },
        )
        assert pts.status_code == 200
        assert len(pts.json()) == 1
        assert pts.json()[0]["fullName"] == "Asha Sharma"

        chunks = client.get(
            "/api/v1/knowledge/chunks",
            headers={
                "Authorization": "Bearer agent-demo-token",
                "X-Clinic-Id": _CLINIC_ID,
            },
        )
        assert chunks.status_code == 200
        assert len(chunks.json()) == 1
        assert chunks.json()[0]["title"] == "Clinic Hours"
        assert "embedding" not in chunks.json()[0]
    finally:
        app.dependency_overrides.clear()
