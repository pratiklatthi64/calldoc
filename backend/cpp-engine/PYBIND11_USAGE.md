# Building and Importing `calldoc_cpp` (`CPP-07`)

This guide explains how to build the C++17 `pybind11` extension (`calldoc_cpp`) and verify it from Python.

## Prerequisites
- Python 3.10+ (64-bit on Windows; verified with Python 3.12.10)
- `pybind11` and `pytest` installed in the active Python environment:
  ```powershell
  python -m pip install pybind11 pytest
  ```
- CMake 3.20+ and a C++17 compiler (MSVC 2022/2026 on Windows, GCC/Clang on Linux/macOS).

## Build & Run C++ + Python Tests (from `calldoc/`)

### Windows (PowerShell + Visual Studio)
```powershell
cmake -S backend/cpp-engine -B backend/cpp-engine/build -A x64
cmake --build backend/cpp-engine/build --config Release
ctest --test-dir backend/cpp-engine/build -C Release --output-on-failure
python -m pytest backend/cpp-engine/tests/test_pybind_smoke.py -v
```
The compiled extension is emitted at:
`backend/cpp-engine/build/Release/calldoc_cpp.cp312-win_amd64.pyd` (filename varies by Python version).

### Linux / macOS
```bash
cmake -S backend/cpp-engine -B backend/cpp-engine/build -DCMAKE_BUILD_TYPE=Release
cmake --build backend/cpp-engine/build
ctest --test-dir backend/cpp-engine/build --output-on-failure
python3 -m pytest backend/cpp-engine/tests/test_pybind_smoke.py -v
```

## Importing from FastAPI (`API-04`)
Add `backend/cpp-engine/build/Release` (Windows) or `backend/cpp-engine/build` (Linux/macOS) to `PYTHONPATH`, or copy the built `.pyd`/`.so` artifact into FastAPI's runtime environment:
```python
import calldoc_cpp
print(calldoc_cpp.engine_health_status())
```
