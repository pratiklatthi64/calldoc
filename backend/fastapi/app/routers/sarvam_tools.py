"""Sarvam Samvaad inbuilt Voice AI custom tool webhooks & post-call sync backed by calldoc_cpp."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections import deque
from datetime import date as dt_date
from datetime import datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.db.repositories import (
    AppointmentRepository,
    BookingConflictError,
    ClinicRepository,
    SchedulingRepository,
)
from app.dependencies import (
    get_appointment_repository,
    get_clinic_repository,
    get_notification_service,
    get_scheduling_repository,
)
from app.errors import ApiDomainError
from app.services.cpp_engine import (
    CppSchedulingEngine,
    local_window_to_utc_pair,
    resolve_timezone,
    rows_to_appointment_records,
    split_schedule_windows_for_date,
)
from app.services.notifications import NotificationService

router = APIRouter(prefix="/api/v1", tags=["sarvam-voice-ai"])

_RECENT_SAMVAAD_CALLS: deque[dict[str, Any]] = deque(maxlen=25)


def _verify_tool_secret(
    settings: Settings = Depends(get_settings),
    x_sarvam_tool_secret: str | None = Header(default=None, alias="X-Sarvam-Tool-Secret"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    expected = (settings.sarvam_tools_secret or "").strip()
    if not expected:
        return
    bearer = (authorization or "").removeprefix("Bearer ").strip()
    if x_sarvam_tool_secret == expected or bearer == expected:
        return
    raise ApiDomainError(
        status_code=401,
        code="UNAUTHORIZED",
        message="Invalid Sarvam tool authentication secret",
    )


def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"[^\d+]", "", (raw or "").strip())
    if len(digits) == 10 and not digits.startswith("+"):
        return f"+91{digits}"
    return digits or (raw or "").strip()


def _normalize_email(raw: str | None) -> str:
    s = (raw or "").strip().lower()
    if not s:
        return ""
    s = re.sub(r"\s+(?:at\s+the\s+rate|at\s+rate|at|एट|अ‍ॅट)\s+", "@", s)
    s = re.sub(r"\s+(?:dot|डॉट)\s+", ".", s)
    s = re.sub(r"\s+(?:underscore)\s+", "_", s)
    s = re.sub(r"\s+(?:dash|hyphen)\s+", "-", s)
    s = re.sub(r"\s*@\s*", "@", s)
    s = re.sub(r"\s*\.\s*", ".", s)
    return re.sub(r"\s+", "", s)


def _normalize_slot_label(raw: str) -> str:
    s = (raw or "").strip().upper()
    m12 = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(AM|PM)$", s)
    if m12:
        return f"{int(m12.group(1)):02d}:{m12.group(2) or '00'} {m12.group(3)}"
    m24 = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m24:
        hr = int(m24.group(1))
        mer = "PM" if hr >= 12 else "AM"
        hr12 = hr if 1 <= hr <= 12 else (hr - 12 if hr > 12 else 12)
        return f"{hr12:02d}:{m24.group(2)} {mer}"
    return (raw or "").strip()


def _build_calendar_url(
    start_utc: datetime,
    end_utc: datetime,
    patient_name: str,
    doctor_name: str,
    clinic_name: str,
) -> str:
    fmt = "%Y%m%dT%H%M%SZ"
    query = urlencode(
        {
            "action": "TEMPLATE",
            "text": f"Doctor Appointment — {doctor_name}",
            "dates": f"{start_utc.strftime(fmt)}/{end_utc.strftime(fmt)}",
            "details": f"Patient: {patient_name} | Clinic: {clinic_name}",
            "location": clinic_name,
        }
    )
    return f"https://calendar.google.com/calendar/render?{query}"


def _resolve_context(
    clinic_repo: ClinicRepository,
    sched_repo: SchedulingRepository,
) -> tuple[dict[str, Any], dict[str, Any]]:
    bundle = clinic_repo.get_primary_clinic_and_doctor()
    if not bundle:
        raise ApiDomainError(
            status_code=404,
            code="NOT_FOUND",
            message="No active clinic or doctor configured",
        )
    clinic = bundle["clinic"]
    doctor = bundle["doctor"]
    full_doc = sched_repo.get_doctor_with_clinic(str(doctor["id"])) or {
        "id": str(doctor["id"]),
        "clinic_id": str(clinic["id"]),
        "full_name": doctor["full_name"],
        "default_slot_minutes": doctor["default_slot_minutes"],
        "timezone": clinic["timezone"],
        "clinic_name": clinic["name"],
    }
    return clinic, full_doc


def _compute_slots_for_date(
    sched_repo: SchedulingRepository,
    doctor: dict[str, Any],
    target_date: dt_date,
) -> tuple[list[str], list[tuple[datetime, datetime]], list[tuple[datetime, datetime]], list[Any]]:
    tz_name = str(doctor["timezone"])
    tz = resolve_timezone(tz_name)
    day_start_utc = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(timezone.utc)
    day_end_utc = day_start_utc + timedelta(days=1)

    schedules = sched_repo.list_doctor_schedules(str(doctor["id"]))
    working_windows, break_windows = split_schedule_windows_for_date(target_date, schedules)
    existing_rows = sched_repo.list_appointments_in_range(
        str(doctor["id"]), day_start_utc.isoformat(), day_end_utc.isoformat()
    )
    slots = CppSchedulingEngine.generate_slots(
        target_date=target_date,
        timezone_name=tz_name,
        working_windows=working_windows,
        break_windows=break_windows,
        existing_appointments=rows_to_appointment_records(existing_rows),
        slot_minutes=int(doctor["default_slot_minutes"]),
    )
    slot_labels = [
        s.starts_at.astimezone(tz).strftime("%I:%M %p").lstrip("0")
        for s in slots
    ]
    # Keep zero-padded labels for deterministic matching too
    padded_labels = [s.starts_at.astimezone(tz).strftime("%I:%M %p") for s in slots]
    work_pairs = [local_window_to_utc_pair(target_date, w, tz_name) for w in working_windows]
    break_pairs = [local_window_to_utc_pair(target_date, b, tz_name) for b in break_windows]
    _ = slot_labels
    return padded_labels, work_pairs, break_pairs, rows_to_appointment_records(existing_rows)


def _find_matching_appointment(
    appt_repo: AppointmentRepository,
    clinic_id: str,
    tz_name: str,
    patient_phone: str,
    target_date: dt_date,
) -> dict[str, Any] | None:
    norm_phone = _normalize_phone(patient_phone)
    tz = resolve_timezone(tz_name)
    rows, _ = appt_repo.list_appointments(clinic_id=clinic_id, page=1, page_size=100)
    for row in rows:
        if str(row.get("status")) not in ("confirmed", "requested"):
            continue
        start_local = datetime.fromisoformat(
            str(row["starts_at"]).replace("Z", "+00:00")
        ).astimezone(tz)
        if start_local.date() != target_date:
            continue
        patient = appt_repo.get_patient_by_id(str(row["patient_id"]))
        if patient and _normalize_phone(str(patient.get("phone") or "")) == norm_phone:
            return row
    return None


class CheckAvailabilityToolRequest(BaseModel):
    date: str


class BookAppointmentToolRequest(BaseModel):
    patient_name: str = ""
    patient_phone: str = ""
    patient_email: str = ""
    date: str = ""
    slot_time: str = ""
    reason_summary: str = ""
    idempotency_key: str | None = None


class RescheduleToolRequest(BaseModel):
    patient_phone: str = ""
    date: str = ""
    new_slot_time: str = ""


class CancelToolRequest(BaseModel):
    patient_phone: str = ""
    date: str = ""


class ClinicInfoToolRequest(BaseModel):
    query: str = ""


@router.post("/sarvam-tools/check-availability", dependencies=[Depends(_verify_tool_secret)])
def sarvam_check_availability(
    payload: CheckAvailabilityToolRequest,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
) -> dict[str, Any]:
    """Sarvam Samvaad tool: compute available slots using C++ calldoc_cpp engine."""
    try:
        target_date = dt_date.fromisoformat(payload.date.strip())
    except ValueError:
        return {
            "status": "error",
            "error_code": "INVALID_DATE",
            "message": "Please provide date in YYYY-MM-DD format.",
        }
    clinic, doctor = _resolve_context(clinic_repo, sched_repo)
    labels, _, _, _ = _compute_slots_for_date(sched_repo, doctor, target_date)
    return {
        "status": "success",
        "date": target_date.isoformat(),
        "timezone": str(doctor["timezone"]),
        "clinic_name": str(clinic["name"]),
        "doctor_name": str(doctor["full_name"]),
        "available_slots": labels,
        "available_count": len(labels),
    }


@router.post("/sarvam-tools/book-appointment", dependencies=[Depends(_verify_tool_secret)])
def sarvam_book_appointment(
    payload: BookAppointmentToolRequest,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
    notifier: NotificationService = Depends(get_notification_service),
) -> dict[str, Any]:
    """Sarvam Samvaad tool: enforce 6 compulsory fields, run C++ conflict check, book, and send email."""
    name = payload.patient_name.strip()
    phone = _normalize_phone(payload.patient_phone)
    email = _normalize_email(payload.patient_email)
    date_str = payload.date.strip()
    slot_label = _normalize_slot_label(payload.slot_time)
    reason = payload.reason_summary.strip()

    missing: list[str] = []
    if len(name) < 2:
        missing.append("patient_name")
    if len(re.sub(r"\D", "", phone)) < 7:
        missing.append("patient_phone")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email):
        missing.append("patient_email")
    try:
        target_date = dt_date.fromisoformat(date_str)
    except ValueError:
        target_date = None
        missing.append("date (YYYY-MM-DD)")
    try:
        parsed_time = datetime.strptime(slot_label.upper(), "%I:%M %p").time()
    except ValueError:
        parsed_time = None
        missing.append("slot_time")
    if len(reason) < 2:
        missing.append("reason_summary")

    if missing or target_date is None or parsed_time is None:
        return {
            "status": "error",
            "error_code": "MISSING_REQUIRED_FIELDS",
            "missing_fields": missing,
            "message": f"Booking blocked until caller provides valid: {', '.join(missing)}.",
        }

    clinic, doctor = _resolve_context(clinic_repo, sched_repo)
    tz_name = str(doctor["timezone"])
    tz = resolve_timezone(tz_name)
    slot_minutes = int(doctor["default_slot_minutes"])
    start_utc = datetime.combine(target_date, parsed_time, tzinfo=tz).astimezone(timezone.utc)
    end_utc = start_utc + timedelta(minutes=slot_minutes)

    labels, work_pairs, break_pairs, existing_records = _compute_slots_for_date(
        sched_repo, doctor, target_date
    )
    try:
        CppSchedulingEngine.assert_no_conflict(
            starts_at=start_utc,
            ends_at=end_utc,
            existing_appointments=existing_records,
            working_windows=work_pairs,
            break_windows=break_pairs,
        )
    except ApiDomainError as exc:
        return {
            "status": "error",
            "error_code": exc.code,
            "message": exc.message,
            "available_slots": labels[:8],
        }

    patient = appt_repo.get_or_create_patient(
        clinic_id=str(clinic["id"]),
        full_name=name,
        phone=phone,
        email=email,
    )
    try:
        created = appt_repo.create_appointment(
            clinic_id=str(clinic["id"]),
            doctor_id=str(doctor["id"]),
            patient_id=str(patient["id"]),
            starts_at_iso=start_utc.isoformat(),
            ends_at_iso=end_utc.isoformat(),
            status="confirmed",
            booking_source="voice",
            idempotency_key=payload.idempotency_key,
            reason_summary=reason,
        )
    except BookingConflictError as exc:
        return {
            "status": "error",
            "error_code": "APPOINTMENT_CONFLICT",
            "message": str(exc),
            "available_slots": labels[:8],
        }

    appt_repo.record_audit_event(
        clinic_id=str(clinic["id"]),
        actor_type="agent",
        action="appointment_created",
        entity_type="appointment",
        entity_id=str(created["id"]),
        metadata={"booking_source": "voice", "provider": "sarvam_samvaad"},
    )
    local_slot = start_utc.astimezone(tz).strftime("%Y-%m-%d %I:%M %p")
    notifier.notify_appointment_event(
        clinic_id=str(clinic["id"]),
        appointment_id=str(created["id"]),
        event="appointment_confirmed",
        patient_name=name,
        patient_email=email,
        clinic_name=str(clinic["name"]),
        doctor_name=str(doctor["full_name"]),
        slot_label=local_slot,
        idempotency_key=payload.idempotency_key or f"sarvam-booking-{created['id']}",
        starts_at_utc=start_utc,
        ends_at_utc=end_utc,
    )
    return {
        "status": "success",
        "appointment_id": str(created["id"]),
        "patient_name": name,
        "patient_phone": phone,
        "patient_email": email,
        "doctor_name": str(doctor["full_name"]),
        "clinic_name": str(clinic["name"]),
        "date": target_date.isoformat(),
        "slot_time": slot_label,
        "reason_summary": reason,
        "google_calendar_url": _build_calendar_url(
            start_utc, end_utc, name, str(doctor["full_name"]), str(clinic["name"])
        ),
    }


@router.post("/sarvam-tools/reschedule-appointment", dependencies=[Depends(_verify_tool_secret)])
def sarvam_reschedule_appointment(
    payload: RescheduleToolRequest,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
    notifier: NotificationService = Depends(get_notification_service),
) -> dict[str, Any]:
    """Sarvam Samvaad tool: validate reschedule via C++ engine & update appointment."""
    try:
        target_date = dt_date.fromisoformat(payload.date.strip())
        new_label = _normalize_slot_label(payload.new_slot_time)
        parsed_time = datetime.strptime(new_label.upper(), "%I:%M %p").time()
    except ValueError:
        return {"status": "error", "message": "Invalid date or new_slot_time format."}

    clinic, doctor = _resolve_context(clinic_repo, sched_repo)
    tz_name = str(doctor["timezone"])
    tz = resolve_timezone(tz_name)
    existing = _find_matching_appointment(
        appt_repo, str(clinic["id"]), tz_name, payload.patient_phone, target_date
    )
    if not existing:
        return {"status": "error", "message": "No active appointment found for that phone and date."}

    start_utc = datetime.combine(target_date, parsed_time, tzinfo=tz).astimezone(timezone.utc)
    end_utc = start_utc + timedelta(minutes=int(doctor["default_slot_minutes"]))
    labels, work_pairs, break_pairs, existing_records = _compute_slots_for_date(
        sched_repo, doctor, target_date
    )
    filtered_records = [r for r in existing_records if str(r.id) != str(existing["id"])]
    if str(existing["status"]) not in ("requested", "confirmed"):
        return {"status": "error", "message": "Cannot reschedule a cancelled or completed appointment."}
    try:
        CppSchedulingEngine.assert_no_conflict(
            starts_at=start_utc,
            ends_at=end_utc,
            existing_appointments=filtered_records,
            working_windows=work_pairs,
            break_windows=break_pairs,
        )
    except ApiDomainError as exc:
        return {"status": "error", "message": exc.message, "available_slots": labels[:8]}

    appt_repo.update_appointment(
        str(existing["id"]),
        {"starts_at": start_utc.isoformat(), "ends_at": end_utc.isoformat()},
    )
    patient = appt_repo.get_patient_by_id(str(existing["patient_id"])) or {}
    notifier.notify_appointment_event(
        clinic_id=str(clinic["id"]),
        appointment_id=str(existing["id"]),
        event="appointment_rescheduled",
        patient_name=str(patient.get("full_name") or "Patient"),
        patient_email=patient.get("email"),
        clinic_name=str(clinic["name"]),
        doctor_name=str(doctor["full_name"]),
        slot_label=start_utc.astimezone(tz).strftime("%Y-%m-%d %I:%M %p"),
        idempotency_key=f"sarvam-resched-{existing['id']}-{new_label}",
        starts_at_utc=start_utc,
        ends_at_utc=end_utc,
    )
    return {
        "status": "success",
        "appointment_id": str(existing["id"]),
        "date": target_date.isoformat(),
        "slot_time": new_label,
    }


@router.post("/sarvam-tools/cancel-appointment", dependencies=[Depends(_verify_tool_secret)])
def sarvam_cancel_appointment(
    payload: CancelToolRequest,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
    notifier: NotificationService = Depends(get_notification_service),
) -> dict[str, Any]:
    """Sarvam Samvaad tool: validate cancellation via C++ rules & cancel appointment."""
    try:
        target_date = dt_date.fromisoformat(payload.date.strip())
    except ValueError:
        return {"status": "error", "message": "Invalid date format (YYYY-MM-DD)."}

    clinic, doctor = _resolve_context(clinic_repo, sched_repo)
    tz_name = str(doctor["timezone"])
    tz = resolve_timezone(tz_name)
    existing = _find_matching_appointment(
        appt_repo, str(clinic["id"]), tz_name, payload.patient_phone, target_date
    )
    if not existing:
        return {"status": "error", "message": "No active appointment found to cancel."}

    try:
        CppSchedulingEngine.assert_transition_allowed(str(existing["status"]), "cancelled")
    except ApiDomainError as exc:
        return {"status": "error", "message": exc.message}

    appt_repo.update_appointment(str(existing["id"]), {"status": "cancelled"})
    patient = appt_repo.get_patient_by_id(str(existing["patient_id"])) or {}
    start_dt = datetime.fromisoformat(str(existing["starts_at"]).replace("Z", "+00:00"))
    notifier.notify_appointment_event(
        clinic_id=str(clinic["id"]),
        appointment_id=str(existing["id"]),
        event="appointment_cancelled",
        patient_name=str(patient.get("full_name") or "Patient"),
        patient_email=patient.get("email"),
        clinic_name=str(clinic["name"]),
        doctor_name=str(doctor["full_name"]),
        slot_label=start_dt.astimezone(tz).strftime("%Y-%m-%d %I:%M %p"),
        idempotency_key=f"sarvam-cancel-{existing['id']}",
    )
    return {"status": "success", "appointment_id": str(existing["id"]), "cancelled": True}


@router.post("/sarvam-tools/clinic-info", dependencies=[Depends(_verify_tool_secret)])
def sarvam_clinic_info(
    payload: ClinicInfoToolRequest,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
) -> dict[str, Any]:
    """Sarvam Samvaad tool: return verified clinic context and knowledge chunks."""
    clinic, doctor = _resolve_context(clinic_repo, sched_repo)
    chunks = clinic_repo.list_knowledge_chunks(clinic_id=str(clinic["id"]), limit=15)
    query_terms = {w for w in re.findall(r"[a-z0-9]+", payload.query.lower()) if len(w) > 2}
    ranked = sorted(
        chunks,
        key=lambda c: sum(
            1
            for t in query_terms
            if t in str(c.get("title", "")).lower() or t in str(c.get("content", "")).lower()
        ),
        reverse=True,
    )
    top_facts = [
        f"{c['title']}: {c['content']}" for c in (ranked[:4] if ranked else chunks[:4])
    ]
    return {
        "status": "success",
        "clinic_name": str(clinic["name"]),
        "clinic_phone": str(clinic["phone_number"]),
        "doctor_name": str(doctor["full_name"]),
        "timezone": str(doctor["timezone"]),
        "facts": " | ".join(top_facts),
    }


@router.post("/webhooks/sarvam")
async def sarvam_post_call_webhook(
    request: Request,
    settings: Settings = Depends(get_settings),
    sarvam_signature: str | None = Header(default=None, alias="Sarvam-Signature"),
    sarvam_timestamp: str | None = Header(default=None, alias="Sarvam-Timestamp"),
) -> dict[str, Any]:
    """Receive and HMAC-SHA256 verify Sarvam Samvaad post-call transcript & variable webhooks."""
    raw_body = await request.body()
    secret = (settings.sarvam_webhook_secret or "").strip()
    if secret:
        if not sarvam_signature or not sarvam_timestamp:
            raise ApiDomainError(
                status_code=401,
                code="UNAUTHORIZED",
                message="Missing Sarvam webhook signature headers",
            )
        signed_payload = f"{sarvam_timestamp}.".encode("utf-8") + raw_body
        expected_sig = hmac.new(
            secret.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected_sig, sarvam_signature.strip()):
            raise ApiDomainError(
                status_code=401,
                code="UNAUTHORIZED",
                message="Invalid Sarvam webhook signature",
            )

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise ApiDomainError(
            status_code=400, code="INVALID_JSON", message="Invalid JSON webhook body"
        ) from exc

    record = {
        "call_id": body.get("call_id") or body.get("session_id") or "unknown",
        "caller_phone": body.get("caller_phone") or "",
        "language": body.get("language") or "",
        "duration_seconds": body.get("duration_seconds"),
        "interaction_transcript": body.get("interaction_transcript") or body.get("transcript") or "",
        "variables": body.get("variables") or {},
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
    _RECENT_SAMVAAD_CALLS.appendleft(record)
    return {"ok": True, "call_id": record["call_id"]}


@router.get("/webhooks/sarvam/calls")
def list_recent_sarvam_calls() -> dict[str, Any]:
    """Return recent Samvaad webhook call records for live dashboard inspection."""
    return {"calls": list(_RECENT_SAMVAAD_CALLS)}


@router.get("/sarvam-tools/latest-receipt")
def sarvam_latest_booking_receipt(
    since: str | None = Query(default=None, description="ISO8601 call start timestamp"),
    patient_phone: str | None = Query(default=None),
    appointment_id: str | None = Query(default=None),
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    sched_repo: SchedulingRepository = Depends(get_scheduling_repository),
    appt_repo: AppointmentRepository = Depends(get_appointment_repository),
) -> dict[str, Any]:
    """Fetch the latest confirmed appointment receipt directly from the database."""
    clinic, doctor = _resolve_context(clinic_repo, sched_repo)
    tz_name = str(doctor["timezone"])
    tz = resolve_timezone(tz_name)

    since_dt: datetime | None = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since.strip().replace("Z", "+00:00"))
        except ValueError:
            since_dt = None

    norm_phone = _normalize_phone(patient_phone) if patient_phone else None
    rows, _ = appt_repo.list_appointments(clinic_id=str(clinic["id"]), page=1, page_size=100)
    # Sort newest created_at first so multiple bookings always return the most recent one
    sorted_rows = sorted(
        rows,
        key=lambda r: str(r.get("created_at") or r.get("starts_at") or ""),
        reverse=True,
    )

    for row in sorted_rows:
        if str(row.get("status")) not in ("confirmed", "requested"):
            continue
        if appointment_id and str(row.get("id")) != appointment_id.strip():
            continue
        if since_dt is not None and not appointment_id:
            try:
                created_dt = datetime.fromisoformat(
                    str(row.get("created_at") or "").replace("Z", "+00:00")
                )
                if created_dt < since_dt:
                    continue
            except ValueError:
                pass

        patient = appt_repo.get_patient_by_id(str(row["patient_id"])) or {}
        if norm_phone and _normalize_phone(str(patient.get("phone") or "")) != norm_phone:
            continue
        if not appointment_id and not norm_phone and str(row.get("booking_source")) != "voice":
            continue

        start_utc = datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00"))
        end_utc = datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00"))
        start_local = start_utc.astimezone(tz)
        patient_name = str(patient.get("full_name") or "Patient")

        return {
            "found": True,
            "receipt": {
                "appointment_id": str(row["id"]),
                "patient_name": patient_name,
                "patient_phone": str(patient.get("phone") or ""),
                "patient_email": str(patient.get("email") or ""),
                "reason_summary": str(row.get("reason_summary") or "Clinic Consultation"),
                "doctor_name": str(doctor["full_name"]),
                "doctor_specialty": str(doctor.get("specialty") or "General Medicine"),
                "clinic_name": str(clinic["name"]),
                "clinic_phone": str(clinic.get("phone_number") or ""),
                "timezone": tz_name,
                "date": start_local.date().isoformat(),
                "slot_time": start_local.strftime("%I:%M %p"),
                "status": str(row.get("status") or "confirmed"),
                "booking_source": str(row.get("booking_source") or "voice"),
                "created_at": str(row.get("created_at") or ""),
                "google_calendar_url": _build_calendar_url(
                    start_utc,
                    end_utc,
                    patient_name,
                    str(doctor["full_name"]),
                    str(clinic["name"]),
                ),
            },
        }

    return {"found": False, "receipt": None}


@router.get("/sarvam-proxy/config")
def get_sarvam_browser_config(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return non-secret Samvaad identifiers for the frontend browser SDK."""
    api_key = (settings.sarvam_samvaad_api_key or "").strip()
    return {
        "configured": bool(api_key and "<your-" not in api_key),
        "orgId": (settings.sarvam_org_id or "").strip(),
        "workspaceId": (settings.sarvam_workspace_id or "").strip(),
        "appId": (settings.sarvam_app_id or "Conversatio-8eea4363-2ed3").strip(),
    }


@router.get("/sarvam-proxy/orgs/{org_id}/workspaces/{workspace_id}/apps/{app_id}/url")
async def proxy_sarvam_signed_url(
    org_id: str,
    workspace_id: str,
    app_id: str,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    """Proxy Sarvam Samvaad runtime signed-URL requests while keeping X-API-Key server-side."""
    api_key = (settings.sarvam_samvaad_api_key or "").strip()
    if not api_key:
        raise ApiDomainError(
            status_code=503,
            code="SARVAM_UNCONFIGURED",
            message="SARVAM_SAMVAAD_API_KEY is not configured on the backend.",
        )
    upstream = (
        f"https://apps.sarvam.ai/api/app-runtime/orgs/{org_id}/"
        f"workspaces/{workspace_id}/apps/{app_id}/url"
    )
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(
            upstream,
            params=dict(request.query_params),
            headers={"X-API-Key": api_key},
        )
    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "application/json"),
    )
