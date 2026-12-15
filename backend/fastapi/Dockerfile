# Multi-stage Dockerfile for CallDoc FastAPI + compiled calldoc_cpp (C++17 + pybind11)

FROM python:3.12-slim AS cpp-builder

WORKDIR /src
RUN apt-get update \
    && apt-get install -y --no-install-recommends cmake g++ make \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "pybind11>=2.13,<3.0"

COPY backend/cpp-engine /src/backend/cpp-engine

RUN cmake -S /src/backend/cpp-engine -B /src/build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build /src/build --parallel \
    && ctest --test-dir /src/build --output-on-failure \
    && mkdir -p /cpp-out \
    && cp /src/build/calldoc_cpp*.so /cpp-out/

FROM python:3.12-slim AS runtime

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser

COPY backend/fastapi/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm -f /tmp/requirements.txt

COPY --from=cpp-builder /cpp-out/calldoc_cpp*.so /app/
COPY backend/fastapi/app /app/app

# Verify compiled C++ module imports cleanly inside the runtime stage
RUN python -c "import calldoc_cpp; print(calldoc_cpp.engine_health_status())"

RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=3)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
