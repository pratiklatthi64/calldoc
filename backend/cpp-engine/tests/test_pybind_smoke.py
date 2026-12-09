"""Python smoke and contract tests for the compiled calldoc_cpp pybind11 module."""

import os
import sys
from pathlib import Path

import pytest

# Allow running pytest directly against the local CMake Release/build output
_BUILD_DIR = Path(__file__).resolve().parent.parent / "build"
for _candidate in (_BUILD_DIR / "Release", _BUILD_DIR / "Debug", _BUILD_DIR):
    if _candidate.is_dir():
        sys.path.insert(0, str(_candidate))

if "CALLDOC_CPP_MODULE_DIR" in os.environ:
    sys.path.insert(0, os.environ["CALLDOC_CPP_MODULE_DIR"])

import calldoc_cpp  # noqa: E402


def test_engine_health_status():
    assert calldoc_cpp.engine_health_status() == "calldoc-cpp-engine-ok"


def test_generate_available_slots_and_validation_error():
    base = 1796860800
    working = [calldoc_cpp.TimeRange(base + 9 * 3600, base + 10 * 3600)]
    breaks = [calldoc_cpp.TimeRange(base + 9 * 3600 + 30 * 60, base + 9 * 3600 + 45 * 60)]
    existing = [
        calldoc_cpp.ExistingAppointment(
            base + 9 * 3600,
            base + 9 * 3600 + 15 * 60,
            calldoc_cpp.AppointmentStatus.Confirmed,
        )
    ]

    slots = calldoc_cpp.generate_available_slots(working, breaks, existing, 15)
    assert len(slots) == 2
    assert slots[0] == calldoc_cpp.TimeRange(base + 9 * 3600 + 15 * 60, base + 9 * 3600 + 30 * 60)
    assert slots[1] == calldoc_cpp.TimeRange(base + 9 * 3600 + 45 * 60, base + 10 * 3600)

    with pytest.raises(ValueError):
        calldoc_cpp.generate_available_slots(working, breaks, existing, 0)


def test_check_appointment_conflict():
    base = 1796860800
    existing = [
        calldoc_cpp.ExistingAppointment(
            base + 9 * 3600,
            base + 9 * 3600 + 15 * 60,
            calldoc_cpp.AppointmentStatus.Requested,
        )
    ]

    conflict = calldoc_cpp.check_appointment_conflict(
        calldoc_cpp.TimeRange(base + 9 * 3600, base + 9 * 3600 + 15 * 60),
        existing,
    )
    assert conflict.has_conflict is True
    assert conflict.code == "APPOINTMENT_CONFLICT"

    adjacent = calldoc_cpp.check_appointment_conflict(
        calldoc_cpp.TimeRange(base + 9 * 3600 + 15 * 60, base + 9 * 3600 + 30 * 60),
        existing,
    )
    assert adjacent.has_conflict is False
    assert adjacent.code == ""


def test_validate_status_transition():
    ok = calldoc_cpp.validate_status_transition(
        calldoc_cpp.AppointmentStatus.Requested,
        calldoc_cpp.AppointmentStatus.Confirmed,
    )
    assert ok.allowed is True
    assert ok.code == ""

    denied = calldoc_cpp.validate_status_transition(
        calldoc_cpp.AppointmentStatus.Cancelled,
        calldoc_cpp.AppointmentStatus.Confirmed,
    )
    assert denied.allowed is False
    assert denied.code == "INVALID_STATE_TRANSITION"
    assert calldoc_cpp.status_to_string(calldoc_cpp.AppointmentStatus.NoShow) == "no_show"
