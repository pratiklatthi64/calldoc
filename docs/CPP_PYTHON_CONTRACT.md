# C++ / Python Integration Contract — CallDoc

> **Status:** Draft — Initialization Phase (Pending Team Approval)

## 1. Purpose

This document defines the boundary, build expectations, error handling, and ownership rules between **`backend/cpp-engine/` (`C++17/20 + CMake`)** and **`backend/fastapi/` (`Python + FastAPI`)** via **`pybind11`**.

> **Note:** Specific C++ classes, structs, and function signatures are intentionally omitted until the team finalizes which core workloads live in C++.

---

## 2. Architectural Boundary

- **C++ Engine (`backend/cpp-engine/`):**
  - Compiled as a Python extension module using **CMake** and **pybind11**.
  - Must remain pure C++17/20 with minimal dependencies (no HTTP, no SQL/Supabase client, no Python `asyncio` coupling).
  - Operates on explicit, typed inputs and returns deterministic outputs.
- **FastAPI Layer (`backend/fastapi/`):**
  - Owns request validation, database reads/writes, and async I/O.
  - Converts validated Pydantic models/primitives into the types expected by the `pybind11` module.

---

## 3. Contract & Safety Guidelines

1. **Explicit C++ Standard:** Target C++17 or C++20 consistently across CMake and all three developer environments (Windows/Linux/macOS).
2. **GIL Management:** Any CPU-bound C++ operation that may block the FastAPI event loop should release the Python GIL (`py::gil_scoped_release`) where safe, or be dispatched via a thread pool.
3. **Exception Translation:** C++ exceptions must be cleanly translated to standard Python exceptions (e.g., `std::invalid_argument` -> `ValueError`, `std::runtime_error` -> `RuntimeError`) so FastAPI can return structured error responses rather than crashing the interpreter.
4. **Memory & Ownership:** Prefer value types, `std::vector`, `std::string`, and `std::optional` across the boundary; avoid raw pointers or manual lifetime management exposed to Python.
5. **Independent Testability:** The C++ engine must have its own unit tests runnable via CMake/CTest independently of FastAPI, plus integration tests from Python via `pytest`.

---

## 4. Decisions Requiring Team Approval

1. **C++ Standard Version:** C++17 vs. C++20.
2. **Exact Engine Responsibilities:** Which specific domain computations will be implemented in C++ vs. Python.
3. **Build & Packaging Workflow:** Editable/in-place CMake build (`scikit-build-core` / `pip install -e .` vs. manual CMake build outputting `.pyd`/`.so` into `backend/fastapi/`).
4. **C++ Test Framework:** Choice of C++ unit testing framework (e.g., GoogleTest, Catch2, or doctest).
5. **Target Platforms:** Supported OS/compilers for all three developers (e.g., MSVC on Windows, GCC/Clang on Linux/macOS).
