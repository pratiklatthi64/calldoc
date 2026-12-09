# CallDoc C++ Core Engine (`backend/cpp-engine/`)

> **Task:** `CPP-01 — Verify compiler and build tools`
> **Status:** Windows build environment verified by Developer 2; pending team confirmation of final C++ standard (`C++17` vs `C++20`) in `docs/CPP_PYTHON_CONTRACT.md`.

---

## 1. Verified Developer Environments

| Developer | OS | Compiler | Compiler Version | CMake Version | Python / pybind11 | Status |
|---|---|---|---|---|---|---|
| **Developer 2 (C++ Lead)** | Windows (`NT 10.0.26300.0`, x64) | MSVC (Visual Studio Community 2026 `18.12.1`) | `14.44.35207` (`Hostx64\x64\cl.exe`) | `4.4.4` | Python `3.12.10` (64-bit), `pybind11 3.1.0`, `pytest 9.2.0` | Verified |
| **Developer 1 (Integration Lead)** | *(Pending)* | *(Pending)* | *(Pending)* | *(Pending)* | *(Pending)* | Pending |
| **Developer 3 (Product/AI Lead)** | *(Pending)* | *(Pending)* | *(Pending)* | *(Pending)* | *(Pending)* | Pending |

---

## 2. Agreed Build Approach (Proposal for `CPP-01`)

- **C++ Standard:** `C++17` (minimum) or `C++20` — to be locked with Developer 1 & 3 before `CPP-02`.
- **Build System:** `CMake` (3.20+ required; verified with `4.4.4`).
- **Python Bridge:** `pybind11` (verified with `3.1.0`) compiled in-process for FastAPI (no separate C++ network service).
- **Windows Compiler Note:** Use **MSVC (x64)** via Visual Studio 2022/2026 ("Desktop development with C++"). Do **not** use legacy 32-bit `MinGW.org` (e.g., GCC 6.3.0), which lacks full C++17/20 support and is incompatible with 64-bit Python extensions.

---

## 3. Windows Setup Instructions

1. **C++ Compiler (MSVC x64):**
   - Install **Visual Studio 2022/2026** (or Build Tools) with the **"Desktop development with C++"** workload (includes MSVC C++ x64/x86 build tools and Windows SDK).
2. **CMake (3.20+):**
   ```powershell
   winget install Kitware.CMake
   ```
   Ensure CMake is added to `PATH`.
3. **Python 3.12 (64-bit) & `pybind11`:**
   ```powershell
   winget install Python.Python.3.12
   python -m pip install --upgrade pip
   python -m pip install pybind11 pytest
   ```
   *(If `python` opens the Microsoft Store, disable the `python.exe` / `python3.exe` entries under Windows Settings -> Apps -> Advanced app settings -> App execution aliases.)*
4. **Verify Installation:**
   ```powershell
   cmake --version
   python --version
   python -m pybind11 --cmakedir
   ```
