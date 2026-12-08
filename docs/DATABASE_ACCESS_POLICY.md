# Database Access Policy & Roles — CallDoc (`DB-04`)

> **Status:** Implemented in `0002_rls_policies.sql` — Pending Team Review

## 1. Purpose

This document defines who can read and modify each data category in CallDoc, how Row-Level Security (RLS) isolates clinics, and the consent, audit, and retention expectations for future production review.

---

## 2. Access Matrix by Role

| Role | Credential Location | Access Scope |
|---|---|---|
| **`anon`** (Unauthenticated client) | Public / browser | **Denied** on all `public` tables. All public booking requests go through FastAPI. |
| **`authenticated`** (Clinic staff JWT) | Browser / API session | **Scoped** to `clinic_id = (auth.jwt() -> 'app_metadata' ->> 'clinic_id')::uuid`. Cannot read or write another clinic's rows. |
| **`service_role` / `postgres`** (FastAPI backend) | Server-only `.env` | Full server-side access for validated FastAPI endpoints, C++ scheduling orchestration, LangGraph tools, and migrations. |

### Table-Level Rules (`authenticated` Role)

- **`clinics`, `doctors`, `doctor_schedules`:** Read-only (`SELECT`) for own clinic.
- **`patients`, `appointments`:** `SELECT`, `INSERT`, and `UPDATE` for own clinic (`WITH CHECK` prevents reassigning `clinic_id`). No `DELETE` (patients use soft delete `deleted_at`; appointments transition status).
- **`call_logs`, `agent_tasks`, `notifications`, `clinic_knowledge_chunks`:** Read-only (`SELECT`) for own clinic; created/updated by FastAPI backend (`service_role`).
- **`audit_events`:** Read-only (`SELECT`) for own clinic; append-only from FastAPI backend (`service_role`). No `UPDATE` or `DELETE` policies exist.

---

## 3. Security Guarantees

1. **No `user_metadata` in RLS:** Policies read `app_metadata.clinic_id` (server-controlled), never `user_metadata` (user-editable).
2. **No `auth.role()`:** Policies use explicit `TO authenticated` clauses plus clinic ownership predicates.
3. **No Privileged Client Keys:** `frontend/` and `agentic-ai/` never hold `SUPABASE_SECRET_KEY` or `DATABASE_URL`.

---

## 4. Consent, Audit & Retention Expectations (For Later Production Review)

- **Development Phase:** Synthetic/demo patient data only.
- **Consent:** Voice and web booking flows must disclose AI reception usage before collecting patient details (`AI-01`).
- **Auditability:** All booking creations, cancellations, reschedules, and staff escalations must write an `audit_events` row.
- **Retention (Pending Legal/Clinic Review before Campaign 8):** Define retention windows for `call_logs` and soft-deleted `patients` records before any real clinic onboarding.
