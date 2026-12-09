"""Availability endpoint (API-05)."""

from datetime import date as dt_date
from datetime import datetime, time, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.db.repositories import SchedulingRepository
from app.dependencies import get_scheduling_repository
from app.errors import ApiDomainError
from app.schemas.appointments import AvailabilityResponse, SlotOut
from app.services.cpp_engine import (
    CppSchedulingEngine,
    resolve_timezone,
    rows_to_appointment_records,
    split_schedule_windows_for_date,
)

router = APIRouter(prefix="/api/v1", tags=["availability"])


@router.get("/availability", response_model=AvailabilityResponse)
def get_availability(
    doctorId: UUID = Query(..., description="Doctor UUID"),
    date: dt_date = Query(..., description="Target date (YYYY-MM-DD)"),
    repo: SchedulingRepository = Depends(get_scheduling_repository),
) -> AvailabilityResponse:
    """Return available appointment slots for a doctor on a given date."""
    doctor = repo.get_doctor_with_clinic(str(doctorId))
    if not doctor:
        raise ApiDomainError(
            status_code=404, code="NOT_FOUND", message="Doctor not found"
        )

    clinic_tz_name = str(doctor["timezone"])
    tz = resolve_timezone(clinic_tz_name)
    day_start_utc = datetime.combine(date, time.min, tzinfo=tz).astimezone(
        timezone.utc
    )
    day_end_utc = day_start_utc + timedelta(days=1)

    schedules = repo.list_doctor_schedules(str(doctorId))
    working_windows, break_windows = split_schedule_windows_for_date(date, schedules)
    existing_rows = repo.list_appointments_in_range(
        str(doctorId),
        day_start_utc.isoformat(),
        day_end_utc.isoformat(),
    )

    slots = CppSchedulingEngine.generate_slots(
        target_date=date,
        timezone_name=clinic_tz_name,
        working_windows=working_windows,
        break_windows=break_windows,
        existing_appointments=rows_to_appointment_records(existing_rows),
        slot_minutes=int(doctor["default_slot_minutes"]),
    )

    return AvailabilityResponse(
        clinicId=UUID(str(doctor["clinic_id"])),
        doctorId=doctorId,
        date=date,
        timezone=clinic_tz_name,
        slotMinutes=int(doctor["default_slot_minutes"]),
        slots=[SlotOut(startsAt=s.starts_at, endsAt=s.ends_at) for s in slots],
    )
