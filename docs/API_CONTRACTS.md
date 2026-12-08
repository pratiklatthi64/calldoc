# API Contracts — CallDoc (`API-02`)

> **Status:** Proposed v1 Vertical Slice — Pending Team Review (Developers 1, 2, and 3)

## 1. Purpose

This document defines the API conventions, error semantics, validation rules, authorization boundaries, and **first-vertical-slice endpoints** between the **Frontend (`React + TypeScript + Vite`)**, **Agentic AI (`LangGraph` tools)**, and **Backend (`Python + FastAPI`)**.

---

## 2. Contract-First Principles

1. **Validate at Boundaries Only:** FastAPI validates all incoming HTTP requests and external service payloads (Sarvam AI, Resend) at the edge using Pydantic models.
2. **One Consistent Error Shape:** Every error response (`4xx` / `5xx`) uses the exact same JSON envelope (implemented in `backend/fastapi/app/errors.py`).
3. **Identifiers & Timestamps:**
   - All resource IDs are **UUID strings**.
   - All datetimes are **ISO-8601 UTC strings** (e.g., `2026-12-10T04:30:00Z`).
4. **Idempotency:** State-changing endpoints that may be retried (`POST /api/v1/appointments`) accept an `Idempotency-Key` header. Reusing a key with the same payload replays the original result; reusing it with a different payload returns `422 IDEMPOTENCY_KEY_REUSED`.

### Standard Error Response Shape
```json
{
  "error": {
    "code": "MACHINE_READABLE_CODE",
    "message": "Human-readable description",
    "details": {}
  }
}
```

### HTTP Status Code Mapping
| Status | Error Code | Meaning |
|---|---|---|
| `400` | `BAD_REQUEST` | Malformed request |
| `401` | `UNAUTHORIZED` | Missing or invalid authentication |
| `403` | `FORBIDDEN` | Authenticated, but not authorized for this clinic/resource |
| `404` | `NOT_FOUND` | Resource not found |
| `409` | `APPOINTMENT_CONFLICT` / `INVALID_STATE_TRANSITION` | Overlapping slot or disallowed lifecycle transition |
| `422` | `VALIDATION_ERROR` / `IDEMPOTENCY_KEY_REUSED` | Schema validation failed or idempotency mismatch |
| `500` | `INTERNAL_SERVER_ERROR` | Unexpected server error (never expose stack traces or secrets) |

---

## 3. Proposed First Vertical Slice (`/api/v1`)

### 3.1 `GET /health` *(Implemented in `API-01`)*
- **Auth:** Public
- **Response (`200`):**
  ```json
  { "status": "ok", "service": "calldoc-fastapi", "environment": "development" }
  ```

### 3.2 `GET /api/v1/availability` *(Target: `API-05`)*
- **Purpose:** Return available appointment slots for a doctor on a given date (computed via C++ engine).
- **Auth:** Public booking context / authenticated staff or agent tool.
- **Query Params:** `doctorId` (UUID, required), `date` (`YYYY-MM-DD`, required).
- **Response (`200`):**
  ```json
  {
    "clinicId": "uuid",
    "doctorId": "uuid",
    "date": "2026-12-10",
    "timezone": "Asia/Kolkata",
    "slotMinutes": 15,
    "slots": [
      { "startsAt": "2026-12-10T04:30:00Z", "endsAt": "2026-12-10T04:45:00Z" }
    ]
  }
  ```

### 3.3 `GET /api/v1/appointments` *(Target: `UI-03`)*
- **Purpose:** Paginated list of appointments for the clinic/doctor dashboard.
- **Auth:** Authenticated clinic staff (`401` / `403` enforced).
- **Query Params:** `page` (default `1`), `pageSize` (default `20`), optional `date` (`YYYY-MM-DD`), `status`, `doctorId`.
- **Response (`200`):**
  ```json
  {
    "data": [
      {
        "id": "uuid",
        "clinicId": "uuid",
        "doctorId": "uuid",
        "patientId": "uuid",
        "startsAt": "2026-12-10T04:30:00Z",
        "endsAt": "2026-12-10T04:45:00Z",
        "status": "confirmed",
        "bookingSource": "web",
        "reasonSummary": "Routine checkup",
        "createdAt": "2026-12-08T12:00:00Z"
      }
    ],
    "pagination": {
      "page": 1,
      "pageSize": 20,
      "totalItems": 1,
      "totalPages": 1
    }
  }
  ```

### 3.4 `POST /api/v1/appointments` *(Target: `API-06`)*
- **Purpose:** Book an appointment (from patient web page, voice agent tool, or staff dashboard).
- **Auth:** Public web booking (scoped to clinic) or authenticated staff/agent service.
- **Headers:** `Idempotency-Key: <string>` (recommended for safe retries).
- **Request Body:**
  ```json
  {
    "doctorId": "uuid",
    "patient": {
      "fullName": "Asha Sharma",
      "phone": "+919876543210",
      "email": "asha@example.com"
    },
    "startsAt": "2026-12-10T04:30:00Z",
    "endsAt": "2026-12-10T04:45:00Z",
    "bookingSource": "web",
    "reasonSummary": "Routine checkup"
  }
  ```
- **Response (`201`):** Created appointment object (same shape as item in `3.3`).
- **Errors:** `409 APPOINTMENT_CONFLICT` if slot is taken; `422 VALIDATION_ERROR` if input is invalid.

### 3.5 `PATCH /api/v1/appointments/{appointmentId}` *(Target: `API-07`)*
- **Purpose:** Cancel (`status: "cancelled"`) or reschedule (`startsAt`, `endsAt`) an appointment, validated against C++ lifecycle rules (`CPP-06`) and DB constraints.
- **Auth:** Authenticated clinic staff or verified booking/agent tool.
- **Request Body (partial):**
  ```json
  {
    "status": "cancelled",
    "startsAt": "2026-12-10T05:00:00Z",
    "endsAt": "2026-12-10T05:15:00Z"
  }
  ```
- **Response (`200`):** Updated appointment object.
- **Errors:** `404 NOT_FOUND`, `409 INVALID_STATE_TRANSITION`, `409 APPOINTMENT_CONFLICT`.

---

## 4. Decisions Requiring Team Approval

1. **JSON Field Casing:** Confirm `camelCase` (shown above, idiomatic for React/TypeScript) vs. `snake_case` (idiomatic for Python/PostgreSQL).
2. **Cancel/Reschedule Route Style:** Confirm single `PATCH /api/v1/appointments/{id}` vs. explicit `POST .../cancel` and `POST .../reschedule` endpoints.
3. **Authentication Mechanism for Clinic Staff & Agent Tools:** Confirm Supabase Auth JWTs verified by FastAPI vs. FastAPI-issued JWTs + service API key for LangGraph tools.
4. **Type Sharing:** Confirm auto-generating TypeScript types from FastAPI's `/openapi.json` vs. maintaining manual TypeScript interfaces in `frontend/`.
