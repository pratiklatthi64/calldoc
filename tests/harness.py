"""Shared cross-module integration test harness for Campaign 7 (INT-01..03).

Wires the real FastAPI app, real LangGraph ReceptionSessionRunner, real
FastApiClinicBackend (via ASGI transport), and CppSchedulingEngine (or stub when
MSVC/CMake is absent locally) against an isolated in-memory synthetic store
that enforces the same uniqueness and double-booking rules as 0001_initial_schema.sql.
"""

from __future__ import annotations

import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FASTAPI_DIR = str(_REPO_ROOT / "backend" / "fastapi")

for _p in (str(_REPO_ROOT), _FASTAPI_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.db.repositories import (  # noqa: E402
    BookingConflictError,
    IdempotencyUniqueViolationError,
    NotificationRepository,
)
from app.dependencies import (  # noqa: E402
    get_appointment_repository,
    get_clinic_repository,
    get_notification_service,
    get_scheduling_repository,
)
from app.main import app as fastapi_app  # noqa: E402
from app.services.cpp_engine import get_cpp_module, set_cpp_module_override  # noqa: E402
from app.services.notifications import EmailDeliveryResult, NotificationService  # noqa: E402

CLINIC_ID = "11111111-1111-4111-8111-111111111111"
OTHER_CLINIC_ID = "99999999-9999-4999-8999-999999999999"
DOCTOR_ID = "22222222-2222-4222-8222-222222222222"


def ensure_cpp_or_contract_stub() -> None:
    try:
        get_cpp_module()
    except RuntimeError:
        from tests.conftest import _ContractCompliantCppStub  # type: ignore[import-not-found]

        set_cpp_module_override(_ContractCompliantCppStub())


class InMemoryClinicStore:
    """Isolated synthetic data store mirroring Supabase 0001_initial_schema.sql constraints."""

    def __init__(self) -> None:
        self.clinics = [
            {
                "id": CLINIC_ID,
                "name": "CallDoc Demo Clinic",
                "phone_number": "+918041239000",
                "timezone": "Asia/Kolkata",
                "created_at": "2026-12-08T00:00:00Z",
            }
        ]
        self.doctors = [
            {
                "id": DOCTOR_ID,
                "clinic_id": CLINIC_ID,
                "full_name": "Dr. Meera Nair",
                "specialty": "General Medicine",
                "default_slot_minutes": 15,
                "is_active": True,
            }
        ]
        # Thursday (day_of_week=4): 09:00-13:00 open, 13:00-14:00 break, 14:00-18:00 open
        self.schedules = [
            {
                "id": "sched-1",
                "doctor_id": DOCTOR_ID,
                "day_of_week": 4,
                "start_time": "09:00",
                "end_time": "13:00",
                "is_available": True,
            },
            {
                "id": "sched-2",
                "doctor_id": DOCTOR_ID,
                "day_of_week": 4,
                "start_time": "13:00",
                "end_time": "14:00",
                "is_available": False,
            },
            {
                "id": "sched-3",
                "doctor_id": DOCTOR_ID,
                "day_of_week": 4,
                "start_time": "14:00",
                "end_time": "18:00",
                "is_available": True,
            },
        ]
        self.patients: list[dict[str, Any]] = []
        self.appointments: list[dict[str, Any]] = []
        self.notifications: list[dict[str, Any]] = []
        self.audits: list[dict[str, Any]] = []


class StoreClinicRepo:
    def __init__(self, store: InMemoryClinicStore) -> None:
        self._store = store

    def get_primary_clinic_and_doctor(self) -> dict[str, Any] | None:
        return {"clinic": self._store.clinics[0], "doctor": self._store.doctors[0]}

    def list_patients(self, clinic_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return [p for p in self._store.patients if p["clinic_id"] == clinic_id][:limit]


class StoreSchedulingRepo:
    def __init__(self, store: InMemoryClinicStore) -> None:
        self._store = store

    def get_doctor_with_clinic(self, doctor_id: str) -> dict[str, Any] | None:
        doc = next((d for d in self._store.doctors if d["id"] == doctor_id), None)
        if not doc:
            return None
        clinic = next(c for c in self._store.clinics if c["id"] == doc["clinic_id"])
        return {**doc, "clinic_name": clinic["name"], "timezone": clinic["timezone"]}

    def list_doctor_schedules(self, doctor_id: str) -> list[dict[str, Any]]:
        return [s for s in self._store.schedules if s["doctor_id"] == doctor_id]

    def list_appointments_in_range(
        self, doctor_id: str, window_start_iso: str, window_end_iso: str
    ) -> list[dict[str, Any]]:
        ws = datetime.fromisoformat(window_start_iso.replace("Z", "+00:00"))
        we = datetime.fromisoformat(window_end_iso.replace("Z", "+00:00"))
        out = []
        for a in self._store.appointments:
            if a["doctor_id"] != doctor_id:
                continue
            s = datetime.fromisoformat(str(a["starts_at"]).replace("Z", "+00:00"))
            e = datetime.fromisoformat(str(a["ends_at"]).replace("Z", "+00:00"))
            if s < we and e > ws:
                out.append(a)
        return out


class StoreAppointmentRepo:
    def __init__(self, store: InMemoryClinicStore) -> None:
        self._store = store

    def get_or_create_patient(
        self, *, clinic_id: str, full_name: str, phone: str, email: str | None
    ) -> dict[str, Any]:
        for p in self._store.patients:
            if p["clinic_id"] == clinic_id and p["phone"] == phone:
                return p
        row = {
            "id": str(uuid.uuid4()),
            "clinic_id": clinic_id,
            "full_name": full_name,
            "phone": phone,
            "email": email,
            "created_at": "2026-12-09T10:00:00Z",
        }
        self._store.patients.append(row)
        return row

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        return next(
            (a for a in self._store.appointments if a.get("idempotency_key") == idempotency_key),
            None,
        )

    def _assert_no_db_overlap(
        self, doctor_id: str, starts_iso: str, ends_iso: str, exclude_id: str | None = None
    ) -> None:
        ns = datetime.fromisoformat(starts_iso.replace("Z", "+00:00"))
        ne = datetime.fromisoformat(ends_iso.replace("Z", "+00:00"))
        for a in self._store.appointments:
            if a["id"] == exclude_id or a["doctor_id"] != doctor_id:
                continue
            if a["status"] not in ("requested", "confirmed"):
                continue
            es = datetime.fromisoformat(str(a["starts_at"]).replace("Z", "+00:00"))
            ee = datetime.fromisoformat(str(a["ends_at"]).replace("Z", "+00:00"))
            if ns < ee and es < ne:
                raise BookingConflictError("no_overlapping_active_appointments")

    def create_appointment(self, **kwargs: Any) -> dict[str, Any]:
        key = kwargs.get("idempotency_key")
        if key and self.get_by_idempotency_key(key):
            raise IdempotencyUniqueViolationError("duplicate idempotency_key")
        if kwargs["status"] in ("requested", "confirmed"):
            self._assert_no_db_overlap(
                kwargs["doctor_id"], kwargs["starts_at_iso"], kwargs["ends_at_iso"]
            )
        row = {
            "id": str(uuid.uuid4()),
            "clinic_id": kwargs["clinic_id"],
            "doctor_id": kwargs["doctor_id"],
            "patient_id": kwargs["patient_id"],
            "starts_at": kwargs["starts_at_iso"],
            "ends_at": kwargs["ends_at_iso"],
            "status": kwargs["status"],
            "booking_source": kwargs["booking_source"],
            "idempotency_key": key,
            "reason_summary": kwargs["reason_summary"],
            "created_at": "2026-12-09T10:00:00Z",
        }
        self._store.appointments.append(row)
        return row

    def get_appointment_by_id(self, appointment_id: str) -> dict[str, Any] | None:
        return next((a for a in self._store.appointments if a["id"] == appointment_id), None)

    def get_patient_by_id(self, patient_id: str) -> dict[str, Any] | None:
        return next((p for p in self._store.patients if p["id"] == patient_id), None)

    def list_appointments(
        self,
        *,
        clinic_id: str,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
        doctor_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = [a for a in self._store.appointments if a["clinic_id"] == clinic_id]
        if status:
            rows = [a for a in rows if a["status"] == status]
        if doctor_id:
            rows = [a for a in rows if a["doctor_id"] == doctor_id]
        return rows[(page - 1) * page_size : page * page_size], len(rows)

    def update_appointment(self, appointment_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        row = self.get_appointment_by_id(appointment_id)
        assert row is not None
        new_status = updates.get("status", row["status"])
        new_start = updates.get("starts_at", row["starts_at"])
        new_end = updates.get("ends_at", row["ends_at"])
        if new_status in ("requested", "confirmed"):
            self._assert_no_db_overlap(
                row["doctor_id"], new_start, new_end, exclude_id=appointment_id
            )
        row.update(updates)
        return row

    def record_audit_event(self, **kwargs: Any) -> None:
        self._store.audits.append(kwargs)


class StoreNotificationRepo:
    def __init__(self, store: InMemoryClinicStore) -> None:
        self._store = store

    def get_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        return next(
            (n for n in self._store.notifications if n["idempotency_key"] == key), None
        )

    def record_notification(self, **kwargs: Any) -> dict[str, Any]:
        row = {"id": str(uuid.uuid4()), "created_at": "2026-12-09T10:00:00Z", **kwargs}
        self._store.notifications.append(row)
        return row

    def update_status(
        self, notification_id: str, status: str, provider_message_id: str | None = None
    ) -> None:
        for n in self._store.notifications:
            if n["id"] == notification_id:
                n["status"] = status
                if provider_message_id is not None:
                    n["provider_message_id"] = provider_message_id


class RecordingEmailSender:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.sent: list[dict[str, str]] = []

    def send(
        self, *, to_email: str, subject: str, text_body: str, idempotency_key: str
    ) -> EmailDeliveryResult:
        self.sent.append({"to": to_email, "subject": subject, "key": idempotency_key})
        if self.should_fail:
            return EmailDeliveryResult(ok=False, error="Simulated Resend outage")
        return EmailDeliveryResult(ok=True, provider_message_id=f"re_{len(self.sent)}")


def mount_store_on_fastapi(
    store: InMemoryClinicStore, *, fail_email: bool = False
) -> RecordingEmailSender:
    ensure_cpp_or_contract_stub()
    email_sender = RecordingEmailSender(should_fail=fail_email)
    notifier = NotificationService(
        repo=StoreNotificationRepo(store),  # type: ignore[arg-type]
        email_sender=email_sender,
    )
    fastapi_app.dependency_overrides[get_clinic_repository] = lambda: StoreClinicRepo(store)
    fastapi_app.dependency_overrides[get_scheduling_repository] = lambda: StoreSchedulingRepo(store)
    fastapi_app.dependency_overrides[get_appointment_repository] = lambda: StoreAppointmentRepo(store)
    fastapi_app.dependency_overrides[get_notification_service] = lambda: notifier
    return email_sender
