# C++ / Python Integration Contract — CallDoc (`CPP-03`)

> **Status:** Proposed Contract (Drafted by Developer 2 for `CPP-03` — Pending Developer 1 Integration Approval)

## 1. Purpose

This document defines the boundary, build expectations, domain types, error handling, and function signatures between **`backend/cpp-engine/` (`C++17 + CMake`)** and **`backend/fastapi/` (`Python + FastAPI`)** via **`pybind11`**.

It aligns directly with:
- Database schema: [`database/migrations/0001_initial_schema.sql`](../database/migrations/0001_initial_schema.sql)
- API contracts: [`docs/API_CONTRACTS.md`](./API_CONTRACTS.md)

---

## 2. Architectural Boundary

- **C++ Engine (`backend/cpp-engine/`):**
  - Compiled as a Python extension module (`calldoc_cpp`) using **CMake** and **pybind11**.
  - Pure **C++17** with minimal dependencies (no HTTP, no SQL/Supabase client, no Python `asyncio` coupling, no timezone database dependency).
  - Operates on explicit, typed inputs and returns deterministic outputs.
  - **Concurrency note:** C++ conflict validation is deterministic pre-flight/business-rule validation; PostgreSQL transactions and the `no_overlapping_active_appointments` `EXCLUDE USING gist` constraint remain the final authority against concurrent double bookings.
- **FastAPI Layer (`backend/fastapi/`):**
  - Owns request validation, authentication, database reads/writes, and async I/O.
  - Owns **timezone conversion** (converting clinic-local `doctor_schedules` `TIME` + target `date` in `clinics.timezone` via Python `zoneinfo` into UTC epoch seconds) and ISO-8601 formatting.
  - Converts validated Pydantic/DB models into the types expected by `calldoc_cpp` and maps C++ results/errors to the API error envelope (`409 APPOINTMENT_CONFLICT`, `409 INVALID_STATE_TRANSITION`, `422 VALIDATION_ERROR`).

---

## 3. Time Representation & Time Zone Boundary

1. **Boundary Unit:** All instants crossing the C++/Python boundary use **UTC Unix epoch seconds (`int64_t`)**.
2. **Half-Open Intervals `[start, end)`:** Every `TimeRange` represents `[start_epoch_sec, end_epoch_sec)` (`start < end`), matching PostgreSQL's `tstzrange(starts_at, ends_at, '[)')` so adjacent appointments (`10:00–10:15` and `10:15–10:30`) do **not** overlap.
3. **Time Zone Responsibility:**
   - **Python (FastAPI):** Resolves clinic `timezone` (e.g., `Asia/Kolkata`) using `zoneinfo.ZoneInfo`, converts local `doctor_schedules` windows for the requested `date` into UTC `TimeRange` objects, and converts returned UTC `TimeRange` slots back to ISO-8601 UTC strings (`YYYY-MM-DDTHH:MM:SSZ`).
   - **C++:** Remains timezone-agnostic and operates purely on UTC `int64_t` epoch seconds and integer minute durations (`int32_t`).

---

## 4. Proposed Domain Types (`namespace calldoc`)

### 4.1 `TimeRange`
Represents a half-open UTC interval `[start_epoch_sec, end_epoch_sec)`.
```cpp
struct TimeRange {
    std::int64_t start_epoch_sec;
    std::int64_t end_epoch_sec;
};
```

### 4.2 `AppointmentStatus`
Matches `appointments.status` in `0001_initial_schema.sql`:
```cpp
enum class AppointmentStatus {
    Requested,   // "requested" (blocks slot)
    Confirmed,   // "confirmed" (blocks slot)
    Cancelled,   // "cancelled" (does not block slot; terminal)
    Completed,   // "completed" (does not block slot; terminal)
    NoShow       // "no_show"   (does not block slot; terminal)
};
```

### 4.3 `ExistingAppointment`
Minimal appointment projection passed from FastAPI to C++ for slot/conflict checks:
```cpp
struct ExistingAppointment {
    std::int64_t start_epoch_sec;
    std::int64_t end_epoch_sec;
    AppointmentStatus status;
};
```
Only `Requested` and `Confirmed` appointments block availability or cause scheduling conflicts (matching `WHERE (status IN ('requested', 'confirmed'))` in `0001_initial_schema.sql`).

### 4.4 Typed Result / Error Types
Instead of vague strings, C++ returns structured result objects with machine-readable codes matching `docs/API_CONTRACTS.md`:

```cpp
struct ConflictCheckResult {
    bool has_conflict;
    std::string code;     // "" | "APPOINTMENT_CONFLICT" | "INVALID_TIME_RANGE" | "OUTSIDE_WORKING_HOURS"
    std::string message;  // Human-readable explanation
};

struct TransitionResult {
    bool allowed;
    AppointmentStatus from_status;
    AppointmentStatus to_status;
    std::string code;     // "" | "INVALID_STATE_TRANSITION"
    std::string message;  // Human-readable explanation
};
```

---

## 5. Proposed Function Signatures (for `CPP-04` to `CPP-07`)

### 5.1 Slot Generation (`CPP-04`)
Generates sorted, non-overlapping candidate slots of `slot_minutes` within `working_windows`, excluding `break_windows`, `existing_appointments` (active only), and any slot starting before `min_start_epoch_sec` (if provided).
```cpp
std::vector<TimeRange> generate_available_slots(
    const std::vector<TimeRange>& working_windows,
    const std::vector<TimeRange>& break_windows,
    const std::vector<ExistingAppointment>& existing_appointments,
    std::int32_t slot_minutes,
    std::optional<std::int64_t> min_start_epoch_sec = std::nullopt
);
```
- **Validation:** Throws `std::invalid_argument` (mapped to Python `ValueError` -> HTTP `422 VALIDATION_ERROR`) if `slot_minutes <= 0` or any input `TimeRange` has `end_epoch_sec <= start_epoch_sec`.

### 5.2 Conflict Validation (`CPP-05`)
Checks whether a `candidate` `[start, end)` interval conflicts with any active `existing_appointments` (and optionally falls within `working_windows` / outside `break_windows` when provided).
```cpp
ConflictCheckResult check_appointment_conflict(
    const TimeRange& candidate,
    const std::vector<ExistingAppointment>& existing_appointments,
    const std::vector<TimeRange>& working_windows = {},
    const std::vector<TimeRange>& break_windows = {}
);
```
- **Boundary rules:**
  - `candidate.end_epoch_sec <= candidate.start_epoch_sec` -> `has_conflict = true`, `code = "INVALID_TIME_RANGE"`.
  - Adjacent intervals (`a.end == b.start`) are **not** conflicts.
  - Overlapping active (`Requested`/`Confirmed`) appointments -> `has_conflict = true`, `code = "APPOINTMENT_CONFLICT"`.
  - `Cancelled`, `Completed`, `NoShow` appointments do **not** cause conflicts.

### 5.3 Appointment Lifecycle Validation (`CPP-06`)
Validates state transitions deterministically:
```cpp
TransitionResult validate_status_transition(
    AppointmentStatus current_status,
    AppointmentStatus target_status
);
```
**Proposed Transition Table (Pending Team Approval):**
| From \ To | `Requested` | `Confirmed` | `Cancelled` | `Completed` | `NoShow` |
|---|---|---|---|---|---|
| `Requested` | No | **Yes** | **Yes** | No | No |
| `Confirmed` | No | No | **Yes** | **Yes** | **Yes** |
| `Cancelled` | No | No | No | No | No |
| `Completed` | No | No | No | No | No |
| `NoShow` | No | No | No | No | No |

*(Self-transitions like `Confirmed -> Confirmed` return `allowed = false, code = "INVALID_STATE_TRANSITION"` unless idempotency handles retries at the API layer.)*

---

## 6. Contract & Safety Guidelines

1. **Explicit C++ Standard:** `C++17` (verified in `CPP-01` / `CPP-02` with MSVC `14.52` / Visual Studio 18 2026 & CMake `4.4.4`).
2. **GIL Management:** CPU-bound batch operations release the Python GIL (`py::gil_scoped_release`) where safe.
3. **Exception Translation:** `std::invalid_argument` -> Python `ValueError`; `std::runtime_error` -> Python `RuntimeError`.
4. **Memory & Ownership:** Value types, `std::vector`, `std::string`, and `std::optional` only across the boundary; no raw pointers exposed to Python.
5. **Independent Testability:** C++ unit tests run via CMake/CTest (`CPP-02`–`CPP-06`), and `pybind11` smoke/integration tests run via `pytest` (`CPP-07` & `API-04`).

---

## 7. Decisions Requiring Team Approval

1. **C++ Standard Version:** Confirm `C++17` (implemented in `CPP-02` `CMakeLists.txt`).
2. **Time Boundary Representation:** Confirm UTC `int64_t` epoch seconds across `pybind11` with Python `zoneinfo` handling clinic timezone conversion.
3. **Lifecycle Transition Table:** Confirm the 5-state transition matrix in Section 5.3 (Developers 1, 2, 3).
4. **Build & Packaging Workflow:** Confirm manual CMake build outputting `.pyd`/`.so` vs. `scikit-build-core` (`pip install -e ./backend/cpp-engine`).
5. **C++ Test Framework:** Confirm `<cassert>` / standard CTest executables vs. adding GoogleTest/Catch2.
