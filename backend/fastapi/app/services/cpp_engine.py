"""Thin FastAPI adapter over the compiled calldoc_cpp pybind11 module (API-04)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.errors import ApiDomainError

_CPP_MODULE_OVERRIDE: Any = None
_CACHED_CPP_MODULE: Any = None

_FALLBACK_TIMEZONES: dict[str, tzinfo] = {
    "UTC": timezone.utc,
    "ETC/UTC": timezone.utc,
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30)),
}


def set_cpp_module_override(module: Any) -> None:
    """Override the C++ module for tests on machines without CMake/MSVC."""
    global _CPP_MODULE_OVERRIDE
    _CPP_MODULE_OVERRIDE = module


def _load_cpp_module() -> Any:
    """Import calldoc_cpp, checking local CMake build directories if needed."""
    try:
        import calldoc_cpp  # type: ignore[import-not-found]

        return calldoc_cpp
    except ImportError:
        resolved_file = Path(__file__).resolve()
        candidates: list[Path] = []
        env_dir = os.environ.get("CALLDOC_CPP_MODULE_DIR")
        if env_dir:
            candidates.append(Path(env_dir))
        if len(resolved_file.parents) > 4:
            cpp_build = resolved_file.parents[4] / "backend" / "cpp-engine" / "build"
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


def get_cpp_module() -> Any:
    """Return the active calldoc_cpp module (lazy-loaded on first use)."""
    global _CACHED_CPP_MODULE
    if _CPP_MODULE_OVERRIDE is not None:
        return _CPP_MODULE_OVERRIDE
    if _CACHED_CPP_MODULE is None:
        _CACHED_CPP_MODULE = _load_cpp_module()
    return _CACHED_CPP_MODULE


def resolve_timezone(tz_name: str) -> tzinfo:
    """Resolve an IANA timezone name, falling back cleanly when tzdata is absent."""
    upper = tz_name.upper()
    if upper in ("UTC", "ETC/UTC"):
        return timezone.utc
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        if tz_name in _FALLBACK_TIMEZONES:
            return _FALLBACK_TIMEZONES[tz_name]
        raise ApiDomainError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=f"Unknown clinic timezone: '{tz_name}'",
        ) from exc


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


def split_schedule_windows_for_date(
    target_date: date,
    schedule_rows: Iterable[dict[str, Any]],
) -> tuple[list[ScheduleWindow], list[ScheduleWindow]]:
    """Split DB `doctor_schedules` rows into working and break ScheduleWindows."""
    weekday_dow = (target_date.weekday() + 1) % 7  # Python Mon=0..Sun=6 -> DB Sun=0..Sat=6
    working: list[ScheduleWindow] = []
    breaks: list[ScheduleWindow] = []

    for row in schedule_rows:
        if int(row["day_of_week"]) != weekday_dow:
            continue
        start_t = (
            row["start_time"]
            if isinstance(row["start_time"], time)
            else time.fromisoformat(str(row["start_time"]))
        )
        end_t = (
            row["end_time"]
            if isinstance(row["end_time"], time)
            else time.fromisoformat(str(row["end_time"]))
        )
        win = ScheduleWindow(start_time=start_t, end_time=end_t)
        if row.get("is_available", True):
            working.append(win)
        else:
            breaks.append(win)

    return working, breaks


def to_cpp_status(status: str) -> Any:
    """Convert a database/API appointment status string to AppointmentStatus."""
    cpp = get_cpp_module()
    status_map = {
        "requested": cpp.AppointmentStatus.Requested,
        "confirmed": cpp.AppointmentStatus.Confirmed,
        "cancelled": cpp.AppointmentStatus.Cancelled,
        "completed": cpp.AppointmentStatus.Completed,
        "no_show": cpp.AppointmentStatus.NoShow,
    }
    normalized = status.strip().lower()
    if normalized not in status_map:
        raise ApiDomainError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=f"Unsupported appointment status: '{status}'",
        )
    return status_map[normalized]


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


def local_window_to_utc_pair(
    target_date: date,
    window: ScheduleWindow,
    tz_name: str,
) -> tuple[datetime, datetime]:
    """Convert a clinic-local ScheduleWindow on target_date into a UTC datetime pair."""
    tz = resolve_timezone(tz_name)
    start_dt = datetime.combine(target_date, window.start_time, tzinfo=tz).astimezone(
        timezone.utc
    )
    end_dt = datetime.combine(target_date, window.end_time, tzinfo=tz).astimezone(
        timezone.utc
    )
    return start_dt, end_dt


def local_window_to_cpp_range(
    target_date: date,
    window: ScheduleWindow,
    tz_name: str,
) -> Any:
    """Convert a clinic-local ScheduleWindow on target_date into a UTC TimeRange."""
    cpp = get_cpp_module()
    start_dt, end_dt = local_window_to_utc_pair(target_date, window, tz_name)
    return cpp.TimeRange(to_epoch_sec(start_dt), to_epoch_sec(end_dt))


def rows_to_appointment_records(
    rows: Iterable[dict[str, Any]],
) -> list[AppointmentRecord]:
    """Convert DB appointment dicts to AppointmentRecord projections."""
    records: list[AppointmentRecord] = []
    for row in rows:
        starts = (
            row["starts_at"]
            if isinstance(row["starts_at"], datetime)
            else datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00"))
        )
        ends = (
            row["ends_at"]
            if isinstance(row["ends_at"], datetime)
            else datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00"))
        )
        records.append(
            AppointmentRecord(
                starts_at=starts,
                ends_at=ends,
                status=str(row["status"]),
            )
        )
    return records


class CppSchedulingEngine:
    """FastAPI-facing service wrapper around the deterministic C++ engine."""

    @staticmethod
    def health_status() -> str:
        return get_cpp_module().engine_health_status()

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
        cpp = get_cpp_module()
        cpp_working = [
            local_window_to_cpp_range(target_date, w, timezone_name)
            for w in working_windows
        ]
        cpp_breaks = [
            local_window_to_cpp_range(target_date, b, timezone_name)
            for b in break_windows
        ]
        cpp_existing = [
            cpp.ExistingAppointment(
                to_epoch_sec(appt.starts_at),
                to_epoch_sec(appt.ends_at),
                to_cpp_status(appt.status),
            )
            for appt in existing_appointments
        ]
        min_epoch = to_epoch_sec(min_start_at) if min_start_at is not None else None

        try:
            raw_slots = cpp.generate_available_slots(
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
        cpp = get_cpp_module()
        candidate = cpp.TimeRange(
            to_epoch_sec(starts_at),
            to_epoch_sec(ends_at),
        )
        cpp_existing = [
            cpp.ExistingAppointment(
                to_epoch_sec(appt.starts_at),
                to_epoch_sec(appt.ends_at),
                to_cpp_status(appt.status),
            )
            for appt in existing_appointments
        ]
        cpp_working = [
            cpp.TimeRange(to_epoch_sec(s), to_epoch_sec(e))
            for s, e in working_windows
        ]
        cpp_breaks = [
            cpp.TimeRange(to_epoch_sec(s), to_epoch_sec(e))
            for s, e in break_windows
        ]

        try:
            result = cpp.check_appointment_conflict(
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
        cpp = get_cpp_module()
        result = cpp.validate_status_transition(
            to_cpp_status(current_status),
            to_cpp_status(target_status),
        )
        if not result.allowed:
            raise ApiDomainError(
                status_code=409,
                code=result.code,
                message=result.message,
            )
