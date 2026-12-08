"""Typed mock scheduling and clinic-info tools for AI-03 prototype."""

from typing import Any

from pydantic import BaseModel, Field


class AvailabilityInput(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")


class BookAppointmentInput(BaseModel):
    patient_name: str = Field(..., min_length=2)
    patient_phone: str = Field(..., min_length=7)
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


class MockClinicBackend:
    """In-memory mock backend simulating FastAPI + C++ + Supabase responses."""

    def __init__(self, force_conflict: bool = False) -> None:
        self.force_conflict = force_conflict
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

    def search_clinic_info(self, data: ClinicInfoInput) -> dict[str, Any]:
        self.tool_calls.append("search_clinic_info")
        q = data.query.lower()
        if "hour" in q or "time" in q or "open" in q:
            return {
                "ok": True,
                "answer": "The clinic is open Monday to Saturday from 9:00 AM to 6:00 PM.",
            }
        if "address" in q or "where" in q or "location" in q:
            return {
                "ok": True,
                "answer": "The clinic is located at Demo Health Centre, Main Road.",
            }
        return {"ok": False, "answer": ""}
