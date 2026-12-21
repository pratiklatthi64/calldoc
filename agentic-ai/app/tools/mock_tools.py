"""Typed mock scheduling and clinic-info tools for AI-03 prototype."""

from typing import Any

from pydantic import BaseModel, Field

from app.rag.retriever import ClinicKnowledgeRetriever


class AvailabilityInput(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


class BookAppointmentInput(BaseModel):
    patient_name: str = Field(..., min_length=2)
    patient_phone: str = Field(..., min_length=7)
    patient_email: str | None = None
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot_time: str = Field(..., min_length=4)
    reason_summary: str | None = None


class CancelAppointmentInput(BaseModel):
    patient_phone: str = Field(..., min_length=7)
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


class RescheduleAppointmentInput(BaseModel):
    patient_phone: str = Field(..., min_length=7)
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    new_slot_time: str = Field(..., min_length=4)


class ClinicInfoInput(BaseModel):
    query: str = Field(..., min_length=2)
    language: str = "en-IN"


class MockClinicBackend:
    """In-memory mock backend simulating FastAPI + C++ + Supabase responses."""

    def __init__(
        self,
        force_conflict: bool = False,
        retriever: ClinicKnowledgeRetriever | None = None,
    ) -> None:
        self.force_conflict = force_conflict
        self.retriever = retriever or ClinicKnowledgeRetriever()
        self.bookings: list[dict[str, Any]] = []
        self.tool_calls: list[str] = []
        self._slots_by_date: dict[str, list[str]] = {
            "2026-12-10": ["10:00 AM", "10:30 AM", "04:00 PM"],
            "2026-12-11": ["09:30 AM", "11:00 AM"],
        }

    def check_availability(self, data: AvailabilityInput) -> dict[str, Any]:
        self.tool_calls.append("check_availability")
        slots = self._slots_by_date.get(data.date, ["10:00 AM", "02:00 PM"])
        return {"ok": True, "date": data.date, "slots": slots}

    def book_appointment(self, data: BookAppointmentInput) -> dict[str, Any]:
        self.tool_calls.append("book_appointment")
        if self.force_conflict:
            return {
                "ok": False,
                "error_code": "APPOINTMENT_CONFLICT",
                "message": "That slot was just taken. Please pick another time.",
            }
        booking = data.model_dump()
        booking["appointment_id"] = f"mock-appt-{len(self.bookings) + 1}"
        booking["status"] = "confirmed"
        self.bookings.append(booking)
        return {"ok": True, "booking": booking}

    def cancel_appointment(self, data: CancelAppointmentInput) -> dict[str, Any]:
        self.tool_calls.append("cancel_appointment")
        return {
            "ok": True,
            "status": "cancelled",
            "patient_phone": data.patient_phone,
            "date": data.date,
        }

    def reschedule_appointment(
        self, data: RescheduleAppointmentInput
    ) -> dict[str, Any]:
        self.tool_calls.append("reschedule_appointment")
        if self.force_conflict:
            return {
                "ok": False,
                "error_code": "APPOINTMENT_CONFLICT",
                "message": "The requested new slot is unavailable.",
            }
        return {
            "ok": True,
            "status": "confirmed",
            "date": data.date,
            "new_slot_time": data.new_slot_time,
        }

    def search_clinic_info(
        self,
        data: ClinicInfoInput,
        clinic_id: str = "clinic-demo-1",
        patient_id: str | None = None,
    ) -> dict[str, Any]:
        self.tool_calls.append("search_clinic_info")
        res = self.retriever.search(
            query=data.query, clinic_id=clinic_id, patient_id=patient_id
        )
        return {
            "ok": res.grounded,
            "answer": res.answer,
            "sources": res.sources,
            "message": res.answer if not res.grounded else None,
        }
