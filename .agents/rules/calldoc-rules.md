---
trigger: always_on
---

# CallDoc — Shared Project Instructions

These rules apply to all three developers and all Antigravity sessions in the `calldoc` repository.

## 1. Product & MVP Boundaries

- **Scope:** CallDoc is an AI-powered clinic reception and coordination platform (phone + web booking + clinic staff/doctor dashboard).
- **MVP Constraints:** One clinic, one doctor, one clinic phone number, one AI receptionist.
- **Administrative Only:** The AI receptionist assists with scheduling, availability, cancellations, rescheduling, and approved clinic info. It must **never** diagnose, prescribe, or make clinical decisions.
- **Safety Escalation:** Clinical questions, emergencies, and uncertain/out-of-scope requests must be handed off to clinic staff or configured emergency guidance.
- **Data Policy:** Use **synthetic/demo patient data only** during development. Do not use the WhatsApp Business API (use voice confirmation, email via Resend, and dashboard updates).

## 2. Agreed Technology Stack & Architecture Rules

- **Stack:** React + TypeScript + Vite (`frontend/`), Python + FastAPI (`backend/fastapi/`), C++17/20 + CMake + `pybind11` (`backend/cpp-engine/`), LangGraph + LangChain (`agentic-ai/`), Sarvam AI (voice), Supabase PostgreSQL + `pgvector` (`database/`), Resend (email).
- **Modular Monolith:** Do not split into microservices or change the stack without explicit team approval.
- **Strict Boundaries:**
  - `frontend/` communicates only with FastAPI — never connect React directly to PostgreSQL with privileged credentials.
  - `agentic-ai/` calls secured FastAPI tools — never bypass auth or access the database directly.
  - FastAPI calls `backend/cpp-engine/` via `pybind11` — do not create a separate C++ network service without approval.
  - C++ handles deterministic scheduling/rules; PostgreSQL transactions and constraints remain the final authority against double booking.
  - Keep AI provider/model configuration behind replaceable adapters where practical.

## 3. Folder Ownership

Coordinate with the module owner before editing files outside your primary area:

- **Developer 1 (Integration Lead):** `backend/fastapi/`, `database/`, `docs/API_CONTRACTS.md`, `docs/DATABASE_SCHEMA.md`, Python/C++ integration, release coordination.
- **Developer 2 (C++ Lead):** `backend/cpp-engine/`, CMake, `pybind11` bindings, `docs/CPP_PYTHON_CONTRACT.md`, C++ unit tests.
- **Developer 3 (Product/AI Lead):** `frontend/`, `agentic-ai/`, `docs/AGENT_TOOLS.md`, Sarvam voice adapter, UI and agent tests.
- **Shared Contracts:** Changes to `docs/` contracts require review from all three developers before dependent implementation.

## 4. Single-Task Workflow & Git Rules

- **One Task at a Time:** Implement only the selected playbook task. No speculative features or unrelated refactors.
- **Inspect Before Editing:** Read existing files and relevant `docs/` contracts first; preserve working code.
- **Testing:** Add or update tests for changed behavior. Run checks and report exact commands and results — never claim a test passed if it was not run.
- **Branching:** Branch from up-to-date `develop` (`feature/<TASK-ID>-<short-name>`). Never commit feature work directly to `main`.
- **Pull Requests:** Stage only intended files, inspect `git status` and `git diff`, open a small PR into `develop`, and require a teammate's review before merging.

## 5. Security, Secrets & Skills

- **Never Commit Secrets:** Never commit `.env` files, API keys, passwords, tokens, or real patient data.
- **No Unapproved Dependencies:** Explain and get approval before adding new packages or dependencies.
- **Skill Usage:** Inspect and use only relevant installed Antigravity skills. Never invent skill names or install new skills/tools without team approval. If an optional skill is missing on a teammate's machine, report it and use standard engineering practices.
