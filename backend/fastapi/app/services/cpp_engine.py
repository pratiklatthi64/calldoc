"""Thin FastAPI adapter over the compiled calldoc_cpp pybind11 module (API-04)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.errors import ApiDomainError


def _load_cpp_module():
    """Import calldoc_cpp, checking local CMake build directories if needed."""
    try:
        import calldoc_cpp  # type: ignore[import-not-found]

        return calldoc_cpp
    except ImportError:
        repo_root = Path(__file__).resolve().parents[4]
        cpp_build = repo_root / "backend" / "cpp-engine" / "build"
        candidates: list[Path] = []
        env_dir = os.environ.get("CALLDOC_CPP_MODULE_DIR")
        if env_dir:
            candidates.append(Path(env_dir))
        candidates.extend([cpp_build / "Release", cpp_build / "Debug", cpp_build])

        for candidate in candidates:
            if candidate.is_dir() and str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))

        try:
            import calldoc_cpp  # type: ignore[import-not-found]

            return calldoc_cpp
        except ImportError as exc:
            raise RuntimeError(
                "Could not import 'calldoc_cpp'. Build backend/cpp-engine with CMake "
                "(see backend/cpp-engine/PYBIND11_USAGE.md) or set CALLDOC_CPP_MODULE_DIR."
            ) from exc


calldoc_cpp = _load_cpp_module()

_STATUS_STR_TO_CPP = {
    "requested": calldoc_cpp.AppointmentStatus.Requested,
    "confirmed": calldoc_cpp.AppointmentStatus.Confirmed,
    "cancelled": calldoc_cpp.AppointmentStatus.Cancelled,
    "completed": calldoc_cpp.AppointmentStatus.Completed,
    "no_show": calldoc_cpp.AppointmentStatus.NoShow,
}


@dataclass(frozen=True)
class ScheduleWindow:
    """Clinic-local working or break window for a specific calendar date."""

    start_time: time
    end_time: time


@dataclass(frozen=True)
class AppointmentRecord:
    """Minimal appointment projection passed to the C++ scheduling engine."""

    starts_at: datetime
    ends_at: datetime
    status: str


@dataclass(frozen=True)
class UtcSlot:
    """UTC slot window returned by the C++ engine."""

    starts_at: datetime
    ends_at: datetime


def to_cpp_status(status: str):
    """Convert a database/API appointment status string to AppointmentStatus."""
    normalized = status.strip().lower()
    if normalized not in _STATUS_STR_TO_CPP:
        raise ApiDomainError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=f"Unsupported appointment status: '{status}'",
        )
    return _STATUS_STR_TO_CPP[normalized]


def to_epoch_sec(dt: datetime) -> int:
    """Convert a timezone-aware datetime to integer UTC epoch seconds."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ApiDomainError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Datetime values must be timezone-aware",
        )
    return int(dt.astimezone(timezone.utc).timestamp())


def epoch_sec_to_utc(epoch_sec: int) -> datetime:
    """Convert UTC epoch seconds back to a timezone-aware UTC datetime."""
    return datetime.fromtimestamp(epoch_sec, tz=timezone.utc)


def local_window_to_cpp_range(
    target_date: date,
    window: ScheduleWindow,
    tz_name: str,
):
    """Convert a clinic-local ScheduleWindow on target_date into a UTC TimeRange."""
    if tz_name.upper() in ("UTC", "ETC/UTC"):
        tz = timezone.utc
    else:
        try:
            tz = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError as exc:
            raise ApiDomainError(
                status_code=422,
                code="VALIDATION_ERROR",
                message=f"Unknown clinic timezone: '{tz_name}'",
            ) from exc
    start_dt = datetime.combine(target_date, window.start_time, tzinfo=tz)
    end_dt = datetime.combine(target_date, window.end_time, tzinfo=tz)
    return calldoc_cpp.TimeRange(to_epoch_sec(start_dt), to_epoch_sec(end_dt))


class CppSchedulingEngine:
    """FastAPI-facing service wrapper around the deterministic C++ engine."""

    @staticmethod
    def health_status() -> str:
        return calldoc_cpp.engine_health_status()

    @staticmethod
    def generate_slots(
        *,
        target_date: date,
        timezone_name: str,
        working_windows: Iterable[ScheduleWindow],
        break_windows: Iterable[ScheduleWindow] = (),
        existing_appointments: Iterable[AppointmentRecord] = (),
        slot_minutes: int,
        min_start_at: datetime | None = None,
    ) -> list[UtcSlot]:
        """Convert clinic schedules & appointments to UTC and generate open slots."""
        cpp_working = [
            local_window_to_cpp_range(target_date, w, timezone_name)
            for w in working_windows
        ]
        cpp_breaks = [
            local_window_to_cpp_range(target_date, b, timezone_name)
            for b in break_windows
        ]
        cpp_existing = [
            calldoc_cpp.ExistingAppointment(
                to_epoch_sec(appt.starts_at),
                to_epoch_sec(appt.ends_at),
                to_cpp_status(appt.status),
            )
            for appt in existing_appointments
        ]
        min_epoch = to_epoch_sec(min_start_at) if min_start_at is not None else None

        try:
            raw_slots = calldoc_cpp.generate_available_slots(
                cpp_working,
                cpp_breaks,
                cpp_existing,
                slot_minutes,
                min_epoch,
            )
        except ValueError as exc:
            raise ApiDomainError(
                status_code=422,
                code="VALIDATION_ERROR",
                message=str(exc),
            ) from exc

        return [
            UtcSlot(
                starts_at=epoch_sec_to_utc(slot.start_epoch_sec),
                ends_at=epoch_sec_to_utc(slot.end_epoch_sec),
            )
            for slot in raw_slots
        ]

    @staticmethod
    def assert_no_conflict(
        *,
        starts_at: datetime,
        ends_at: datetime,
        existing_appointments: Iterable[AppointmentRecord] = (),
        working_windows: Iterable[tuple[datetime, datetime]] = (),
        break_windows: Iterable[tuple[datetime, datetime]] = (),
    ) -> None:
        """Validate candidate interval against C++ conflict rules, raising ApiDomainError on conflict."""
        candidate = calldoc_cpp.TimeRange(
            to_epoch_sec(starts_at),
            to_epoch_sec(ends_at),
        )
        cpp_existing = [
            calldoc_cpp.ExistingAppointment(
                to_epoch_sec(appt.starts_at),
                to_epoch_sec(appt.ends_at),
                to_cpp_status(appt.status),
            )
            for appt in existing_appointments
        ]
        cpp_working = [
            calldoc_cpp.TimeRange(to_epoch_sec(s), to_epoch_sec(e))
            for s, e in working_windows
        ]
        cpp_breaks = [
            calldoc_cpp.TimeRange(to_epoch_sec(s), to_epoch_sec(e))
            for s, e in break_windows
        ]

        try:
            result = calldoc_cpp.check_appointment_conflict(
                candidate,
                cpp_existing,
                cpp_working,
                cpp_breaks,
            )
        except ValueError as exc:
            raise ApiDomainError(
                status_code=422,
                code="VALIDATION_ERROR",
                message=str(exc),
            ) from exc

        if result.has_conflict:
            status_code = 422 if result.code == "INVALID_TIME_RANGE" else 409
            raise ApiDomainError(
                status_code=status_code,
                code=result.code,
                message=result.message,
            )

    @staticmethod
    def assert_transition_allowed(current_status: str, target_status: str) -> None:
        """Validate lifecycle transition via C++, raising ApiDomainError (409) if disallowed."""
        result = calldoc_cpp.validate_status_transition(
            to_cpp_status(current_status),
            to_cpp_status(target_status),
        )
        if not result.allowed:
            raise ApiDomainError(
                status_code=409,
                code=result.code,
                message=result.message,
            )
