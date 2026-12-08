# System Architecture — CallDoc

> **Status:** Draft — Initialization Phase (Pending Team Approval)

## 1. Purpose

This document defines the high-level system architecture, component responsibilities, trust boundaries, and data flow for **CallDoc**, an AI-powered clinic reception and coordination platform. It serves as the shared architectural reference for all three developers before module implementation begins.

---

## 2. Agreed Technology Stack

| Layer | Technology | Role |
|---|---|---|
| Frontend | React + TypeScript + Vite | Clinic staff dashboard and web UI |
| Backend API | Python + FastAPI | HTTP/WebSocket API, orchestration, auth, external integrations |
| Core Engine | C++17/20 + CMake | High-performance core scheduling/coordination logic |
| Python–C++ Bridge | pybind11 | In-process native bindings between FastAPI and the C++ engine |
| Agentic AI | LangGraph + LangChain | Stateful multi-step AI reception and coordination workflows |
| Voice AI | Sarvam AI | Speech-to-text, text-to-speech, and voice call handling |
| Database | Supabase PostgreSQL + pgvector | Relational persistence and vector similarity search |
| Email | Resend | Transactional notifications and appointment communications |
| Version Control | Git + GitHub | Source control and collaborative PR workflow |

---

## 3. Component Boundaries & Responsibilities

```text
+-----------------------------------------------------------------------+
|                        Frontend (React + TS + Vite)                   |
|  - Clinic reception dashboard, schedules, call logs, admin views      |
+-----------------------------------+-----------------------------------+
                                    | HTTPS / WebSocket (JSON)
                                    v
+-----------------------------------------------------------------------+
|                       Backend (Python + FastAPI)                      |
|  - Request validation, authentication, authorization                  |
|  - REST/WebSocket API surface                                         |
|  - External service adapters (Sarvam AI, Resend, Supabase)            |
+----------------+----------------------------------+-------------------+
                 | pybind11 (in-process)            | Python calls
                 v                                  v
+---------------------------------+  +----------------------------------+
|   Core Engine (C++17/20/CMake)  |  |  Agentic AI (LangGraph/LangChain)|
|  - Deterministic core algorithms|  |  - Reception & coordination flows|
|  - Performance-critical logic   |  |  - Bounded tool execution        |
+---------------------------------+  +----------------------------------+
                                                    |
                                                    v
+-----------------------------------------------------------------------+
|               Database (Supabase PostgreSQL + pgvector)               |
|  - Source of truth for clinic data, schedules, logs, and embeddings   |
+-----------------------------------------------------------------------+
```

### Module Ownership & Boundaries

1. **`frontend/` (React + TypeScript + Vite)**
   - Owns user interface, client-side state, and API consumption.
   - Must not contain business rules, database credentials, or direct third-party AI/email keys.

2. **`backend/fastapi/` (Python + FastAPI)**
   - Owns the API boundary, input validation, authentication/authorization, and coordination between the C++ engine, Agentic AI workflows, Sarvam AI, Resend, and Supabase.
   - Serves as the single entry point for the frontend and external webhooks.

3. **`backend/cpp-engine/` (C++17/20 + CMake + pybind11)**
   - Owns performance-critical or deterministic core computation exposed to Python via `pybind11`.
   - Must remain independent of HTTP, database drivers, and AI SDKs.

4. **`agentic-ai/` (LangGraph + LangChain)**
   - Owns agent state graphs, prompt/workflow definitions, and tool bindings.
   - Must not hold unrestricted database, filesystem, or external API access; all side effects go through validated backend/service boundaries.

5. **`database/` (Supabase PostgreSQL + pgvector)**
   - Owns schema definitions, migrations, indexes, and vector storage.

---

## 4. Trust Boundaries

- **Client -> FastAPI:** Untrusted user input; must be authenticated and validated at the API boundary.
- **Sarvam AI / External Webhooks -> FastAPI:** Untrusted external payloads; must be signature-verified (where supported) and schema-validated.
- **Agentic AI -> Tools/Database:** Bounded autonomy; consequential writes and external communications (e.g., sending emails via Resend) require explicit validation and auditable logging.
- **FastAPI -> C++ Engine:** Internal boundary; FastAPI validates external inputs before passing typed arguments across `pybind11`.

---

## 5. Decisions Requiring Team Approval

Before writing application code, the team must agree on:

1. **Exact C++ Engine Scope:** Which specific algorithms or workloads (e.g., slot optimization, conflict resolution, triage scoring) belong in `backend/cpp-engine/` versus Python.
2. **Authentication & Tenancy Model:** Whether CallDoc is single-clinic or multi-tenant, and whether Supabase Auth or custom JWTs in FastAPI will be used.
3. **Voice Integration Mode:** Real-time streaming (WebSockets/telephony) vs. asynchronous call processing with Sarvam AI.
4. **Deployment Topology:** Local development setup (Docker Compose vs. native) and target hosting environment for FastAPI + compiled C++ extensions.
5. **Module Ownership Split:** Which of the three developers owns which primary modules for parallel feature work.
