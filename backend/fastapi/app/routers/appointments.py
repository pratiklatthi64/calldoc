"""Appointments endpoints: list, book, cancel, and reschedule (API-06 / API-07)."""

import math
from datetime import datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from app.db.repositories import (
    AppointmentRepository,
    BookingConflictError,
    IdempotencyUniqueViolationError,
    SchedulingRepository,
)
from app.dependencies import (
    AuthContext,
    get_appointment_repository,
    get_notification_service,
    get_scheduling_repository,
    require_clinic_auth,
)
from app.errors import ApiDomainError
from app.schemas.appointments import (
    AppointmentListResponse,
    AppointmentOut,
    AppointmentStatusLiteral,
    CreateAppointmentRequest,
    PaginationMeta,
    UpdateAppointmentRequest,
)
from app.services.cpp_engine import (
    CppSchedulingEngine,
    local_window_to_utc_pair,
    resolve_timezone,
    rows_to_appointment_records,
    split_schedule_windows_for_date,
)
from app.services.notifications import NotificationService

router = APIRouter(prefix="/api/v1", tags=["appointments"])


def _row_to_out(row: dict[str, Any]) -> AppointmentOut:
    return AppointmentOut(
        id=UUID(str(row["id"])),
        clinicId=UUID(str(row["clinic_id"])),
        doctorId=UUID(str(row["doctor_id"])),
        patientId=UUID(str(row["patient_id"])),
        startsAt=row["starts_at"],
        endsAt=row["ends_at"],
        status=row["status"],
        bookingSource=row["booking_source"],
        reasonSummary=row.get("reason_summary"),
        createdAt=row["created_at"],
    )


def _same_booking_intent(
    existing: dict[str, Any], payload: CreateAppointmentRequest, patient_id: str
) -> bool:
    existing_start = datetime.fromisoformat(
        str(existing["starts_at"]).replace("Z", "+00:00")
    )
    existing_end = datetime.fromisoformat(
        str(existing["ends_at"]).replace("Z", "+00:00")
    )
    req_start = payload.startsAt.astimezone(timezone.utc)
    req_end = payload.endsAt.astimezone(timezone.utc)
    return (
        str(existing["doctor_id"]) == str(payload.doctorId)
        and str(existing["patient_id"]) == patient_id
        and existing_start == req_start
        and existing_end == req_end
        and str(existing["booking_source"]) == payload.bookingSource
    )


@router.post("/appointments", response_model=AppointmentOut, status_code=201)
def create_appointment(
    payload: CreateAppointmentRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
    notifier: NotificationService = Depends(get_notification_service),
) -> AppointmentOut:
    """Create a new appointment with C++ conflict validation, DB lock, and idempotency."""
    if payload.endsAt <= payload.startsAt:
        raise ApiDomainError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="endsAt must be after startsAt",
        )

    doctor = sched_repo.get_doctor_with_clinic(str(payload.doctorId))
    if not doctor:
        raise ApiDomainError(
            status_code=404, code="NOT_FOUND", message="Doctor not found"
        )

    clinic_id = str(doctor["clinic_id"])
    clinic_tz_name = str(doctor["timezone"])

    patient = appt_repo.get_or_create_patient(
        clinic_id=clinic_id,
        full_name=payload.patient.fullName,
        phone=payload.patient.phone,
        email=payload.patient.email,
    )
    patient_id = str(patient["id"])

    # 1. Idempotency replay / mismatch check
    if idempotency_key:
        existing = appt_repo.get_by_idempotency_key(idempotency_key)
        if existing:
            if not _same_booking_intent(existing, payload, patient_id):
                raise ApiDomainError(
                    status_code=422,
                    code="IDEMPOTENCY_KEY_REUSED",
                    message="Idempotency key reused with a different booking payload",
                )
            response.status_code = 200
            return _row_to_out(existing)

    # 2. Re-check availability & working hours via C++ engine before insert
    tz = resolve_timezone(clinic_tz_name)
    local_date = payload.startsAt.astimezone(tz).date()
    day_start_utc = datetime.combine(local_date, time.min, tzinfo=tz).astimezone(
        timezone.utc
    )
    day_end_utc = day_start_utc + timedelta(days=1)

    schedules = sched_repo.list_doctor_schedules(str(payload.doctorId))
    working_windows, break_windows = split_schedule_windows_for_date(
        local_date, schedules
    )
    existing_appts = sched_repo.list_appointments_in_range(
        str(payload.doctorId),
        day_start_utc.isoformat(),
        day_end_utc.isoformat(),
    )

    CppSchedulingEngine.assert_no_conflict(
        starts_at=payload.startsAt.astimezone(timezone.utc),
        ends_at=payload.endsAt.astimezone(timezone.utc),
        existing_appointments=rows_to_appointment_records(existing_appts),
        working_windows=[
            local_window_to_utc_pair(local_date, w, clinic_tz_name)
            for w in working_windows
        ],
        break_windows=[
            local_window_to_utc_pair(local_date, b, clinic_tz_name)
            for b in break_windows
        ],
    )

    # 3. Insert into PostgreSQL (GIST exclusion constraint is final concurrency authority)
    try:
        created = appt_repo.create_appointment(
            clinic_id=clinic_id,
            doctor_id=str(payload.doctorId),
            patient_id=patient_id,
            starts_at_iso=payload.startsAt.astimezone(timezone.utc).isoformat(),
            ends_at_iso=payload.endsAt.astimezone(timezone.utc).isoformat(),
            status="confirmed",
            booking_source=payload.bookingSource,
            idempotency_key=idempotency_key,
            reason_summary=payload.reasonSummary,
        )
    except BookingConflictError as exc:
        raise ApiDomainError(
            status_code=409, code="APPOINTMENT_CONFLICT", message=str(exc)
        ) from exc
    except IdempotencyUniqueViolationError as exc:
        if idempotency_key:
            raced = appt_repo.get_by_idempotency_key(idempotency_key)
            if raced and _same_booking_intent(raced, payload, patient_id):
                response.status_code = 200
                return _row_to_out(raced)
        raise ApiDomainError(
            status_code=422,
            code="IDEMPOTENCY_KEY_REUSED",
            message="Idempotency key conflict on concurrent retry",
        ) from exc

    # 4. Audit + isolated notification trigger (email failure never corrupts booking)
    actor_type = "agent" if payload.bookingSource == "voice" else (
        "staff" if payload.bookingSource == "staff" else "patient"
    )
    appt_repo.record_audit_event(
        clinic_id=clinic_id,
        actor_type=actor_type,
        action="appointment_created",
        entity_type="appointment",
        entity_id=str(created["id"]),
        metadata={"booking_source": payload.bookingSource},
    )

    local_slot_str = payload.startsAt.astimezone(tz).strftime("%Y-%m-%d %I:%M %p")
    notifier.notify_appointment_event(
        clinic_id=clinic_id,
        appointment_id=str(created["id"]),
        event="appointment_confirmed",
        patient_name=payload.patient.fullName,
        patient_email=payload.patient.email,
        clinic_name=str(doctor["clinic_name"]),
        doctor_name=str(doctor["full_name"]),
        slot_label=local_slot_str,
        idempotency_key=idempotency_key or f"booking-{created['id']}",
        starts_at_utc=payload.startsAt.astimezone(timezone.utc),
        ends_at_utc=payload.endsAt.astimezone(timezone.utc),
    )

    return _row_to_out(created)


@router.get("/appointments", response_model=AppointmentListResponse)
def list_appointments(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
    status: AppointmentStatusLiteral | None = Query(default=None),
    doctorId: UUID | None = Query(default=None),
    auth: AuthContext = Depends(require_clinic_auth),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
) -> AppointmentListResponse:
    """List paginated appointments scoped to the authenticated clinic."""
    rows, total = appt_repo.list_appointments(
        clinic_id=auth.clinic_id,
        page=page,
        page_size=pageSize,
        status=status,
        doctor_id=str(doctorId) if doctorId else None,
    )
    total_pages = max(1, math.ceil(total / pageSize)) if total > 0 else 0
    return AppointmentListResponse(
        data=[_row_to_out(r) for r in rows],
        pagination=PaginationMeta(
            page=page,
            pageSize=pageSize,
            totalItems=total,
            totalPages=total_pages,
        ),
    )


@router.patch("/appointments/{appointmentId}", response_model=AppointmentOut)
def update_appointment(
    appointmentId: UUID,
    payload: UpdateAppointmentRequest,
    auth: AuthContext = Depends(require_clinic_auth),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
    notifier: NotificationService = Depends(get_notification_service),
) -> AppointmentOut:
    """Cancel, transition status, or reschedule an appointment via C++ rules."""
    existing = appt_repo.get_appointment_by_id(str(appointmentId))
    if not existing:
        raise ApiDomainError(
            status_code=404, code="NOT_FOUND", message="Appointment not found"
        )

    if str(existing["clinic_id"]) != auth.clinic_id:
        raise ApiDomainError(
            status_code=403,
            code="FORBIDDEN",
            message="Not authorized to modify appointments for another clinic",
        )

    updates: dict[str, Any] = {}
    current_status = str(existing["status"])
    target_status = payload.status

    if target_status is not None:
        CppSchedulingEngine.assert_transition_allowed(current_status, target_status)
        updates["status"] = target_status

    is_reschedule = payload.startsAt is not None or payload.endsAt is not None
    doctor: dict[str, Any] | None = None
    tz = None

    if is_reschedule:
        effective_status = target_status or current_status
        if effective_status not in ("requested", "confirmed"):
            raise ApiDomainError(
                status_code=409,
                code="INVALID_STATE_TRANSITION",
                message="Cannot reschedule a cancelled, completed, or no-show appointment",
            )

        new_start = (
            payload.startsAt.astimezone(timezone.utc)
            if payload.startsAt is not None
            else datetime.fromisoformat(str(existing["starts_at"]).replace("Z", "+00:00"))
        )
        new_end = (
            payload.endsAt.astimezone(timezone.utc)
            if payload.endsAt is not None
            else datetime.fromisoformat(str(existing["ends_at"]).replace("Z", "+00:00"))
        )
        if new_end <= new_start:
            raise ApiDomainError(
                status_code=422,
                code="VALIDATION_ERROR",
                message="endsAt must be after startsAt",
            )

        doctor = sched_repo.get_doctor_with_clinic(str(existing["doctor_id"]))
        if not doctor:
            raise ApiDomainError(
                status_code=404, code="NOT_FOUND", message="Doctor not found"
            )

        clinic_tz_name = str(doctor["timezone"])
        tz = resolve_timezone(clinic_tz_name)
        local_date = new_start.astimezone(tz).date()
        day_start_utc = datetime.combine(local_date, time.min, tzinfo=tz).astimezone(
            timezone.utc
        )
        day_end_utc = day_start_utc + timedelta(days=1)

        schedules = sched_repo.list_doctor_schedules(str(existing["doctor_id"]))
        working_windows, break_windows = split_schedule_windows_for_date(
            local_date, schedules
        )
        other_appts = [
            a
            for a in sched_repo.list_appointments_in_range(
                str(existing["doctor_id"]),
                day_start_utc.isoformat(),
                day_end_utc.isoformat(),
            )
            if str(a.get("id")) != str(appointmentId)
        ]

        CppSchedulingEngine.assert_no_conflict(
            starts_at=new_start,
            ends_at=new_end,
            existing_appointments=rows_to_appointment_records(other_appts),
            working_windows=[
                local_window_to_utc_pair(local_date, w, clinic_tz_name)
                for w in working_windows
            ],
            break_windows=[
                local_window_to_utc_pair(local_date, b, clinic_tz_name)
                for b in break_windows
            ],
        )
        updates["starts_at"] = new_start.isoformat()
        updates["ends_at"] = new_end.isoformat()

    if payload.reasonSummary is not None:
        updates["reason_summary"] = payload.reasonSummary

    if not updates:
        return _row_to_out(existing)

    try:
        updated = appt_repo.update_appointment(str(appointmentId), updates)
    except BookingConflictError as exc:
        raise ApiDomainError(
            status_code=409, code="APPOINTMENT_CONFLICT", message=str(exc)
        ) from exc

    action = (
        "appointment_cancelled"
        if target_status == "cancelled"
        else ("appointment_rescheduled" if is_reschedule else "appointment_updated")
    )
    appt_repo.record_audit_event(
        clinic_id=auth.clinic_id,
        actor_type=auth.actor_type,
        action=action,
        entity_type="appointment",
        entity_id=str(appointmentId),
        metadata={"updated_fields": sorted(updates.keys())},
    )

    if target_status == "cancelled" or is_reschedule:
        if doctor is None:
            doctor = sched_repo.get_doctor_with_clinic(str(existing["doctor_id"]))
        patient = appt_repo.get_patient_by_id(str(existing["patient_id"]))
        if doctor and patient:
            if tz is None:
                tz = resolve_timezone(str(doctor["timezone"]))
            updated_start_utc = datetime.fromisoformat(
                str(updated["starts_at"]).replace("Z", "+00:00")
            )
            updated_end_utc = datetime.fromisoformat(
                str(updated["ends_at"]).replace("Z", "+00:00")
            )
            slot_dt = updated_start_utc.astimezone(tz)
            event = (
                "appointment_cancelled"
                if target_status == "cancelled"
                else "appointment_rescheduled"
            )
            notifier.notify_appointment_event(
                clinic_id=auth.clinic_id,
                appointment_id=str(appointmentId),
                event=event,
                patient_name=str(patient["full_name"]),
                patient_email=patient.get("email"),
                clinic_name=str(doctor["clinic_name"]),
                doctor_name=str(doctor["full_name"]),
                slot_label=slot_dt.strftime("%Y-%m-%d %I:%M %p"),
                idempotency_key=f"{event}-{appointmentId}-{updated['starts_at']}",
                starts_at_utc=updated_start_utc,
                ends_at_utc=updated_end_utc,
            )

    return _row_to_out(updated)
