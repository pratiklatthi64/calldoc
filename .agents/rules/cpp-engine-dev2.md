# Developer 2 — C++ Core Engine (`backend/cpp-engine/`)

> **Status:** Draft contribution for `ACC-01` (Pending team review & merge into `develop`)

## 1. Ownership & Boundaries
- **Primary ownership:** `backend/cpp-engine/` (C++ source, CMake configuration, `pybind11` bindings, and C++ unit tests).
- **Shared contracts (require team/Developer 1 review before editing):**
  - `docs/CPP_PYTHON_CONTRACT.md` (domain types, function signatures, error mapping)
  - `docs/DATABASE_SCHEMA.md` (scheduling/double-booking constraint review)
  - `docs/API_CONTRACTS.md` (API <-> C++ mapping review)
- **Strict isolation:** `backend/cpp-engine/` must remain pure C++17/20 with **no** HTTP, SQL/Supabase, AI SDK, or `asyncio` dependencies. FastAPI calls it in-process via `pybind11` (never as a separate microservice).

## 2. Coding Standards
- **C++ Standard:** C++17/20 (exact version locked in `CPP-01`), compiled with warnings enabled and consistent cross-platform CMake configuration.
- **Deterministic logic only:** Slot generation, conflict detection, and appointment lifecycle transitions must be pure and deterministic. PostgreSQL transactions/constraints remain the final authority against concurrent double bookings.
- **Boundary safety (`pybind11`):**
  - Use value types, `std::vector`, `std::string`, and `std::optional` across the Python/C++ boundary (no raw pointers or manual lifetime management exposed to Python).
  - Translate C++ exceptions cleanly to standard Python exceptions (e.g., `std::invalid_argument` -> `ValueError`, `std::runtime_error` -> `RuntimeError`).
  - Release the Python GIL (`py::gil_scoped_release`) for CPU-bound work where safe.

## 3. Testing Expectations
- **C++ unit tests:** Every scheduling/lifecycle rule must have unit tests runnable independently via CMake/CTest (covering normal, boundary, and invalid-input cases).
- **Python bridge tests:** Expose only reviewed functions in `pybind11` and verify import/execution with a Python smoke test (`pytest`) before integrating with FastAPI.
- **Honest reporting:** Only mark a task complete after build and test commands are actually run and passing on the documented toolchain.

## 4. Security & Repository Hygiene
- Never commit secrets, `.env` files, or real patient data.
- Never commit C++ or CMake build artifacts (`build/`, `cmake-build-*/`, `CMakeCache.txt`, `CMakeFiles/`, `*.o`, `*.obj`, `*.pyd`, `*.so`, `*.dll`, `*.exe`).

## 5. Single-Task Workflow
- Work on **one task at a time** in playbook order (`CPP-01` -> `CPP-07`), only after Campaign 0 and Campaign 1 gates pass.
- Branch from updated `develop` using `feature/CPP-XX-short-name`.
- Do not invent unapproved schemas, API routes, or C++ signatures—record pending decisions in `docs/CPP_PYTHON_CONTRACT.md` first.
- Open a PR into `develop` for teammate review before merging.
