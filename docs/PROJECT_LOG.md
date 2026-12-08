# CallDoc — Development Progress & Feature Log

> **Purpose:** A plain-English running log of everything built, configured, and verified in CallDoc—so you can always see what was done, why it exists, which files changed, and what comes next.

---

## Current Status Summary

| Campaign | Task Range | Status | Notes |
|---|---|---|---|
| **0. Initialization Quality Gate** | `INIT-01` – `INIT-03` | **Done** | Verified structure, checked for secrets, committed & pushed to `develop` (`d900f7f`) |
| **1. Antigravity Command Centre** | `ACC-01` – `ACC-03` | **In Progress** | `ACC-01` rules drafted on `feature/ACC-01-shared-project-instructions`; PR review pending |
| **2. Data Vault (Supabase)** | `DB-01` – `DB-04` | Not Started | Next up for Developer 1 after Campaign 1 |
| **3. C++ Core Engine** | `CPP-01` – `CPP-07` | Not Started | Owned by Developer 2 |
| **4. Backend Command Centre (FastAPI)** | `API-01` – `API-07` | Not Started | Owned by Developer 1 |
| **5. Agentic Brain (LangGraph)** | `AI-01` – `AI-06` | Not Started | Owned by Developer 3 |
| **6. Patient UI, Voice & Notifications** | `UI-01` – `UI-04`, `VOICE-01` – `VOICE-03`, `NOTIFY-01` | Not Started | Owned by Developer 3 (Dev 1 assists with `NOTIFY-01` & API wiring) |
| **7. Full Integration & Release** | `INT-01` – `INT-04` | Not Started | Team-wide |
| **8. Deployment** | `DEP-01` – `DEP-03` | Locked | Unlocks only after Campaign 7 passes |

---

## Completed & In-Progress Work Log

### 1. Project Initialization (`INIT-01`, `INIT-02`, `INIT-03`) — **Done**
- **Branch:** `develop`
- **Commit:** `d900f7f` (`chore: initialize calldoc project structure and architecture docs`)
- **Owner:** Developer 1
- **What was done:**
  1. **Created the modular monolith folder layout** so each developer has a clean workspace:
     - `frontend/` — React + TypeScript + Vite web app (Developer 3)
     - `backend/fastapi/` — Python + FastAPI API & orchestration (Developer 1)
     - `backend/cpp-engine/` — C++17/20 + CMake + `pybind11` scheduling engine (Developer 2)
     - `agentic-ai/` — LangGraph + LangChain workflows (Developer 3)
     - `database/` — Supabase PostgreSQL + `pgvector` schemas & migrations (Developer 1)
     - `docs/` — Architecture, contracts, and workflow documentation (Shared)
     - `tests/` — Cross-module integration tests (Shared)
     - `.agents/` — Shared Antigravity rules and team instructions (Shared)
  2. **Created root configuration & overview files:**
     - `README.md` — Project overview, agreed tech stack, folder map, and documentation links.
     - `.gitignore` — Prevents `.env` secrets, `node_modules/`, Python `.venv`/`__pycache__/`, C++/CMake build outputs (`*.pyd`, `*.so`, `build/`), and IDE files from entering Git.
  3. **Created 6 foundational contract & architecture docs in `docs/`** (with unapproved technical details explicitly marked as pending team decisions):
     - `docs/SYSTEM_ARCHITECTURE.md` — Component responsibilities, data flow, and trust boundaries.
     - `docs/API_CONTRACTS.md` — Contract-first rules, standard error shape, status codes, and idempotency guidelines.
     - `docs/CPP_PYTHON_CONTRACT.md` — `pybind11` boundary, GIL management, C++ exception translation, and CMake expectations.
     - `docs/DATABASE_SCHEMA.md` — PostgreSQL integrity, data minimization, safe migration, and `pgvector` principles.
     - `docs/AGENT_TOOLS.md` — Bounded AI autonomy, typed tool interfaces, human escalation, and verification rules.
     - `docs/GIT_WORKFLOW.md` — `main` / `develop` / `feature/*` branching, PR review, and commit rules.
- **Verification (`INIT-01` & `INIT-02`):**
  - Confirmed all 9 required directories, 6 docs, `README.md`, and `.gitignore` exist.
  - Scanned repository: `0` `.env` files and `0` secret/key pattern hits found.
  - Verified clean push to `origin/develop`.

---

### 2. Shared Antigravity Project Instructions (`ACC-01`) — **In Progress (Pending PR Review)**
- **Branch:** `feature/ACC-01-shared-project-instructions`
- **Owner:** Developer 1 (for review by Developers 2 & 3)
- **What was done:**
  - Created `.agents/rules/calldoc-rules.md` (`trigger: always_on`) so Antigravity automatically enforces the same project rules for all three developers:
    - MVP scope (1 clinic, 1 doctor, 1 phone number, administrative-only AI, synthetic data, no WhatsApp API)
    - Modular monolith boundaries (React -> FastAPI -> C++ `pybind11` / Supabase; LangGraph -> secured FastAPI tools)
    - Folder ownership per developer
    - Single-task workflow, testing, and Git PR rules
    - Secret protection and skill usage rules
  - Created `docs/PROJECT_LOG.md` (this file) to keep a human-readable record of all completed tasks and features.
- **Next step:** Commit and push `feature/ACC-01-shared-project-instructions`, open a PR into `develop`, and have a teammate review and merge it (which also completes `ACC-03`).

---

## Template for Future Entries

Copy this block whenever a new task or feature is completed:

```markdown
### [TASK-ID] — [Feature / Task Name] — **[Status]**
- **Branch / PR:** `feature/...` -> `develop`
- **Owner:** Developer [1 / 2 / 3]
- **What was built & why:**
  - ...
- **Files added/modified:**
  - ...
- **Checks / Tests run:**
  - `command` -> result
- **Pending decisions / notes:**
  - ...
```
