# API Contracts — CallDoc

> **Status:** Draft — Initialization Phase (Pending Team Approval)

## 1. Purpose

This document establishes the API design conventions, error semantics, validation rules, and contract-first workflow between the **Frontend (`React + TypeScript + Vite`)** and the **Backend (`Python + FastAPI`)**, as well as external webhook boundaries (such as **Sarvam AI**).

> **Note:** Specific endpoints and payload schemas are intentionally omitted until the team approves the feature scope and domain models.

---

## 2. Contract-First Principles

1. **Define Before Implementing:** Endpoint paths, request/response schemas (Pydantic in FastAPI, TypeScript interfaces in `frontend/`), and error codes must be agreed upon before implementation.
2. **Validate at Boundaries Only:** FastAPI validates all incoming HTTP/WebSocket requests and external third-party responses (Sarvam AI, Resend webhooks, etc.) at the edge.
3. **Prefer Additive Changes:** Extend existing response/request models with optional fields rather than breaking existing consumers.
4. **One Consistent Error Shape:** Every API error response must use the same structure.

---

## 3. Standard Conventions (Proposed Baseline)

### Naming & URLs
- **REST paths:** Plural nouns, no verbs (e.g., `/api/v1/<resources>`).
- **JSON fields & query params:** Consistent casing across frontend and backend (see Decision #1 below).
- **Pagination:** All list endpoints should support pagination (`page`, `pageSize` or cursor-based) and return pagination metadata.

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
| Status | Meaning |
|---|---|
| `400` | Malformed request |
| `401` | Unauthenticated |
| `403` | Authenticated, but not authorized |
| `404` | Resource not found |
| `409` | Conflict (e.g., scheduling conflict, duplicate state) |
| `422` | Semantic/schema validation failed |
| `500` | Internal server error (never expose stack traces or secrets) |

### Idempotency
State-changing operations that may be retried (e.g., appointment booking, outbound email triggers via Resend, webhook ingestion) should support an `Idempotency-Key` header or deterministic deduplication key.

---

## 4. Decisions Requiring Team Approval

1. **JSON Field Casing:** `camelCase` (idiomatic TypeScript/JSON) vs. `snake_case` (idiomatic Python/PostgreSQL) across the FastAPI boundary.
2. **API Versioning Strategy:** URL prefix (`/api/v1/...`) vs. header-based versioning.
3. **Real-Time Transport:** WebSockets vs. Server-Sent Events (SSE) for live call transcripts, reception status, and dashboard updates.
4. **Pagination Style:** Offset-based (`page`/`pageSize`) vs. cursor-based pagination for call logs and appointments.
5. **Type Sharing:** Manual TypeScript interfaces vs. auto-generating TypeScript types from FastAPI's OpenAPI schema.
6. **Core Endpoint List:** Approved list of v1 resources and operations before backend/frontend implementation starts.
