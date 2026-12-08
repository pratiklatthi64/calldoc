# Git & GitHub Workflow — CallDoc

> **Status:** Active Team Convention (Pending Any Team Refinements)

## 1. Purpose

This document defines the branching, pull request, code review, and collaboration rules for the three developers working on the shared **CallDoc** GitHub repository (`https://github.com/pratiklatthi64/calldoc.git`).

---

## 2. Branching Model

- **`main`** — Stable, production-ready branch. Direct commits are prohibited; changes enter only via reviewed Pull Requests from `develop` (or approved hotfixes).
- **`develop`** — Integration branch where completed features are merged and tested together.
- **`feature/<module>-<short-description>`** — Short-lived branches created from `develop` for individual tasks (e.g., `feature/frontend-dashboard-shell`, `feature/cpp-scheduler-core`, `feature/agent-booking-flow`).
- **`fix/<module>-<short-description>`** — Bugfix branches created from `develop` (or `main` for urgent hotfixes).

---

## 3. Team Collaboration Rules

1. **Small, Reviewable PRs:** Keep pull requests focused on a single feature or fix so teammates can review them quickly.
2. **Module Coordination:** Avoid modifying another developer's module without prior coordination.
3. **Contract-First Changes:** Shared contracts (`docs/API_CONTRACTS.md`, `docs/CPP_PYTHON_CONTRACT.md`, `docs/DATABASE_SCHEMA.md`, `docs/AGENT_TOOLS.md`) must be reviewed and approved before dependent implementation begins.
4. **Never Commit Secrets:** `.env` files, API keys (Supabase, Sarvam AI, Resend, LLM keys), and local credentials must never be committed.
5. **No Destructive Git Commands:** Do not force-push (`git push --force`) or rewrite shared history on `main` or `develop`.

---

## 4. Standard Feature Workflow

```bash
# 1. Sync develop
git checkout develop
git pull origin develop

# 2. Create a feature branch
git checkout -b feature/<module>-<short-name>

# 3. Work, test locally, and commit focused changes
git status
git add <files>
git commit -m "<type>(<scope>): <concise summary>"

# 4. Push branch and open a Pull Request to develop
git push -u origin feature/<module>-<short-name>
```

---

## 5. Decisions Requiring Team Approval

1. **Branch Protection Rules on GitHub:** Require at least 1–2 teammate approvals before merging into `develop` and `main`.
2. **Commit Message Convention:** Formalize Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`) across all PRs.
3. **CI Checks:** Agree on GitHub Actions checks (linting, `pytest`, CMake build/test, Vite build) required before PR merge.
4. **Squash vs. Merge Commit:** Choose PR merge strategy on GitHub (`Squash and merge` vs. `Create a merge commit`).
