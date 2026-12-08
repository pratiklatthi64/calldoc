# CallDoc

AI-powered clinic reception and coordination platform with agentic AI, voice automation, and intelligent appointment management.

---

## Development Status

**Current Phase:** Project Initialization (Structure & Architecture Documentation)

- Repository structure and foundational architecture/contract documents are initialized.
- Application code, API endpoints, and database schemas are **not yet implemented** and are awaiting team review and approval of the shared contracts in `docs/`.

---

## Agreed Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React + TypeScript + Vite |
| Backend API | Python + FastAPI |
| Core Engine | C++17/20 + CMake |
| Python–C++ Integration | pybind11 |
| Agentic AI | LangGraph + LangChain |
| Voice AI | Sarvam AI |
| Database | Supabase PostgreSQL + pgvector |
| Email | Resend |
| Version Control | Git + GitHub |

---

## Repository Structure

```text
calldoc/
├── frontend/               # React + TypeScript + Vite web application
├── backend/
│   ├── fastapi/            # Python + FastAPI API and service orchestration
│   └── cpp-engine/         # C++17/20 + CMake core engine & pybind11 bindings
├── agentic-ai/             # LangGraph + LangChain workflows and agent tools
├── database/               # Supabase PostgreSQL + pgvector schemas & migrations
├── docs/                   # Architecture, contracts, and team workflow docs
├── tests/                  # Cross-module and integration test suites
├── .agents/                # Shared agent workspace/configuration
├── .gitignore              # Git exclusions for React, Python, C++, CMake, IDEs, secrets
└── README.md               # Project overview and documentation index
```

---

## Documentation

Before implementing any module, review and approve the relevant contracts in `docs/`:

- [System Architecture](docs/SYSTEM_ARCHITECTURE.md)
- [API Contracts](docs/API_CONTRACTS.md)
- [C++ / Python Integration Contract](docs/CPP_PYTHON_CONTRACT.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Agent Tools & Boundaries](docs/AGENT_TOOLS.md)
- [Git & GitHub Workflow](docs/GIT_WORKFLOW.md)

---

## Team Collaboration

- **`main`**: Stable branch (PRs only).
- **`develop`**: Integration branch.
- **Feature branches**: `feature/<module>-<short-description>` branched from `develop`.
- Keep PRs small and reviewable, coordinate before touching another developer's module, and never commit `.env` files or secrets.
