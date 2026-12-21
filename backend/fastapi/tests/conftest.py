"""Pytest configuration for FastAPI tests.

Uses the compiled `calldoc_cpp` pybind11 binary when present (Developer 2 / CI),
and falls back to a contract-compliant stub when CMake/MSVC is unavailable locally.
"""

from dataclasses import dataclass
from enum import Enum

import pytest

from app.services.cpp_engine import get_cpp_module, set_cpp_module_override


class _StubAppointmentStatus(str, Enum):
    Requested = "requested"
    Confirmed = "confirmed"
    Cancelled = "cancelled"
    Completed = "completed"
    NoShow = "no_show"


@dataclass
class _StubTimeRange:
    start_epoch_sec: int
    end_epoch_sec: int


@dataclass
class _StubExistingAppointment:
    start_epoch_sec: int
    end_epoch_sec: int
    status: _StubAppointmentStatus = _StubAppointmentStatus.Requested


@dataclass
class _StubConflictResult:
    has_conflict: bool
    code: str
    message: str


@dataclass
class _StubTransitionResult:
    allowed: bool
    from_status: _StubAppointmentStatus
    to_status: _StubAppointmentStatus
    code: str
    message: str


class _ContractCompliantCppStub:
    AppointmentStatus = _StubAppointmentStatus
    TimeRange = _StubTimeRange
    ExistingAppointment = _StubExistingAppointment

    def engine_health_status(self) -> str:
        return "calldoc-cpp-engine-ok"

    def status_to_string(self, status: _StubAppointmentStatus) -> str:
        return status.value

    def generate_available_slots(
        self,
        working_windows: list[_StubTimeRange],
        break_windows: list[_StubTimeRange],
        existing_appointments: list[_StubExistingAppointment],
        slot_minutes: int,
        min_start_epoch_sec: int | None = None,
    ) -> list[_StubTimeRange]:
        if slot_minutes <= 0:
            raise ValueError("slot_minutes must be greater than 0")
        step = slot_minutes * 60
        blocked = [(b.start_epoch_sec, b.end_epoch_sec) for b in break_windows]
        blocked.extend(
            (a.start_epoch_sec, a.end_epoch_sec)
            for a in existing_appointments
            if a.status
            in (_StubAppointmentStatus.Requested, _StubAppointmentStatus.Confirmed)
        )
        slots: list[_StubTimeRange] = []
        for w in working_windows:
            cur = w.start_epoch_sec
            while cur <= w.end_epoch_sec - step:
                if min_start_epoch_sec is None or cur >= min_start_epoch_sec:
                    end = cur + step
                    if not any(cur < be and bs < end for bs, be in blocked):
                        slots.append(_StubTimeRange(cur, end))
                cur += step
        return slots

    def check_appointment_conflict(
        self,
        candidate: _StubTimeRange,
        existing_appointments: list[_StubExistingAppointment],
        working_windows: list[_StubTimeRange] | None = None,
        break_windows: list[_StubTimeRange] | None = None,
    ) -> _StubConflictResult:
        if candidate.end_epoch_sec <= candidate.start_epoch_sec:
            return _StubConflictResult(
                True, "INVALID_TIME_RANGE", "end must exceed start"
            )
        if working_windows:
            if not any(
                w.start_epoch_sec <= candidate.start_epoch_sec
                and candidate.end_epoch_sec <= w.end_epoch_sec
                for w in working_windows
            ):
                return _StubConflictResult(
                    True, "OUTSIDE_WORKING_HOURS", "Outside working hours"
                )
        for brk in break_windows or []:
            if candidate.start_epoch_sec < brk.end_epoch_sec and brk.start_epoch_sec < candidate.end_epoch_sec:
                return _StubConflictResult(
                    True, "APPOINTMENT_CONFLICT", "Overlaps break"
                )
        for a in existing_appointments:
            if a.status in (
                _StubAppointmentStatus.Requested,
                _StubAppointmentStatus.Confirmed,
            ):
                if (
                    candidate.start_epoch_sec < a.end_epoch_sec
                    and a.start_epoch_sec < candidate.end_epoch_sec
                ):
                    return _StubConflictResult(
                        True, "APPOINTMENT_CONFLICT", "Overlaps active appointment"
                    )
        return _StubConflictResult(False, "", "")

    def validate_status_transition(
        self,
        current_status: _StubAppointmentStatus,
        target_status: _StubAppointmentStatus,
    ) -> _StubTransitionResult:
        allowed_map = {
            _StubAppointmentStatus.Requested: {
                _StubAppointmentStatus.Confirmed,
                _StubAppointmentStatus.Cancelled,
            },
            _StubAppointmentStatus.Confirmed: {
                _StubAppointmentStatus.Cancelled,
                _StubAppointmentStatus.Completed,
                _StubAppointmentStatus.NoShow,
            },
        }
        if target_status in allowed_map.get(current_status, set()):
            return _StubTransitionResult(True, current_status, target_status, "", "")
        return _StubTransitionResult(
            False,
            current_status,
            target_status,
            "INVALID_STATE_TRANSITION",
            "Not allowed",
        )


@pytest.fixture(autouse=True, scope="session")
def _ensure_cpp_engine_available():
    try:
        get_cpp_module()
    except RuntimeError:
        set_cpp_module_override(_ContractCompliantCppStub())
    yield
    set_cpp_module_override(None)
