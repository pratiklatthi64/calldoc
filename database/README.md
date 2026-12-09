# CallDoc Database — Build Summary & Test Log (Campaign 2)

> **Purpose:** A complete, study-friendly record of everything built in the CallDoc database (`DB-01` through `DB-04`), why each design choice was made, and the exact tests run against `calldoc-dev`.

---

## 1. Environment & Project (`DB-01`)

- **Supabase Project:** `calldoc-dev`
- **Project Ref / ID:** `fgqxklrttozifodqbutu`
- **Region:** `ap-south-1` (Mumbai)
- **PostgreSQL Version:** `17`
- **API URL:** `https://fgqxklrttozifodqbutu.supabase.co`
- **Setup Guide:** [../docs/SUPABASE_SETUP.md](../docs/SUPABASE_SETUP.md)

---

## 2. Schema & Migrations (`DB-02` & `DB-03`)

Migration file: [migrations/0001_initial_schema.sql](./migrations/0001_initial_schema.sql)  
Design doc: [../docs/DATABASE_SCHEMA.md](../docs/DATABASE_SCHEMA.md)

### Extensions Enabled (in `extensions` schema)
- **`vector` (`pgvector` v0.8.2):** Enables `extensions.vector(1536)` columns and HNSW cosine similarity indexes for clinic knowledge retrieval (RAG).
- **`btree_gist`:** Enables combining `=` (on `doctor_id`) with `&&` (overlapping `tstzrange`) in a PostgreSQL `EXCLUDE USING gist` constraint to block double bookings at the database level.

### Tables Created (10 Tables in `public`)

| Table | Purpose | Key Constraints & Design Choices |
|---|---|---|
| `clinics` | Clinic config & timezone (MVP: 1 clinic) | `UUID` PK (`gen_random_uuid()`), unique `phone_number`, default `Asia/Kolkata` timezone |
| `doctors` | Doctor profile linked to a clinic | FK to `clinics`, `default_slot_minutes > 0`, `is_active` |
| `doctor_schedules` | Weekly working hours & breaks | FK to `doctors`, `day_of_week` (`0–6`), `end_time > start_time`, `is_available` |
| `patients` | Minimal synthetic patient contact info | Soft-delete `deleted_at TIMESTAMPTZ`; partial unique index `uq_patients_clinic_phone_active` on `(clinic_id, phone) WHERE deleted_at IS NULL` |
| `appointments` | Source of truth for bookings | `status` check (`requested`, `confirmed`, `cancelled`, `completed`, `no_show`), `booking_source` (`web`, `voice`, `staff`), `UNIQUE idempotency_key`, `ends_at > starts_at`, `EXCLUDE USING gist` double-booking guard |
| `call_logs` | Voice & web AI session records | Nullable `patient_id` (until identified), `channel` (`voice`, `web`), `escalated_to_staff`, short non-diagnostic `summary` |
| `agent_tasks` | LangGraph task & handoff tracking | FK to `clinics` & `call_logs`, `JSONB payload` |
| `notifications` | Email (Resend) & dashboard alerts | `channel` (`email`, `dashboard`), `status` (`pending`, `sent`, `failed`), `UNIQUE idempotency_key` |
| `clinic_knowledge_chunks` | Approved clinic FAQ/policy chunks | `embedding extensions.vector(1536)`, HNSW cosine index `idx_clinic_knowledge_embedding` |
| `audit_events` | Append-only audit trail | `actor_type` (`patient`, `staff`, `agent`, `system`), `action`, `entity_type`, `entity_id`, `JSONB metadata` |

### Why These Patterns Were Used
- **Soft Delete (`deleted_at` on `patients`):** Marks a patient inactive without deleting their historical `appointments`, `call_logs`, or `audit_events`.
- **Database Double-Booking Guard (`EXCLUDE USING gist`):** Even if two concurrent requests pass Python/C++ checks at the same millisecond, PostgreSQL rejects the second overlapping `requested`/`confirmed` booking for the same doctor.
- **Idempotency Keys (`idempotency_key`):** Prevents duplicate appointments or duplicate Resend emails when a network request or AI tool call is retried.
- **Hardened `set_updated_at()` Trigger:** Automatically updates `updated_at` on row edits with `SET search_path = ''` for security.

---

## 3. Row-Level Security & Access Policies (`DB-04`)

Migration file: [migrations/0002_rls_policies.sql](./migrations/0002_rls_policies.sql)  
Policy doc: [../docs/DATABASE_ACCESS_POLICY.md](../docs/DATABASE_ACCESS_POLICY.md)

- **RLS Enabled:** Enabled on all 10 `public` tables.
- **`public.current_clinic_id()`:** `SECURITY INVOKER` SQL helper reading `auth.jwt() -> 'app_metadata' ->> 'clinic_id'` (never `user_metadata`, which is user-editable).
- **`anon` Role:** Zero policies — all unauthenticated direct queries are **denied**.
- **`authenticated` Role:** Scoped strictly to rows matching `current_clinic_id()` (`SELECT` on all clinic tables; `SELECT`/`INSERT`/`UPDATE` on `patients` and `appointments` with `WITH CHECK` preventing `clinic_id` reassignment).
- **`audit_events`:** Append-only (`SELECT` only for `authenticated`; no `UPDATE` or `DELETE` policies).
- **`service_role` / `postgres`:** Server-only (`backend/fastapi/`) for backend orchestration and migrations.

---

## 4. Tests Performed & Verified Results

All tests were executed against `calldoc-dev` (`fgqxklrttozifodqbutu`) via `supabase_mcp`. Synthetic test rows were rolled back cleanly so the database remains clean.

| # | Test / Check | Method | Outcome |
|---|---|---|---|
| 1 | Apply initial schema migration (`0001_initial_schema`) | `supabase_mcp` `apply_migration` | **PASS** (`{"success": true}`) |
| 2 | Verify all 10 tables exist with RLS enabled | `execute_sql` on `pg_tables` (`schemaname = 'public'`) | **PASS** (10/10 tables returned `rowsecurity: true`) |
| 3 | Double-booking exclusion constraint test | Rolled-back `DO $$` inserting overlapping `confirmed` + `requested` appointments for same doctor | **PASS** (`exclusion_violation` raised and caught) |
| 4 | Apply RLS policies migration (`0002_rls_policies`) | `supabase_mcp` `apply_migration` | **PASS** (`{"success": true}`) |
| 5 | Negative test: `anon` role read on `patients` | Rolled-back `DO $$` with `role = 'anon'` | **PASS** (`0` rows visible) |
| 6 | Positive + cross-clinic read test: `authenticated` Clinic A staff | Rolled-back `DO $$` with `app_metadata.clinic_id = Clinic A` (with Clinic A & B rows present) | **PASS** (`1` row visible — Clinic A only) |
| 7 | Negative cross-clinic write test: Clinic A inserting into Clinic B | Rolled-back `DO $$` inserting `clinic_id = Clinic B` as Clinic A staff | **PASS** (blocked with `insufficient_privilege`) |
| 8 | Supabase security advisor lints | `supabase_mcp` `get_advisors` (`type: "security"`) | **PASS** (`0` security lints) |
| 9 | Synthetic demo seed script ([seeds/001_demo_clinic.sql](./seeds/001_demo_clinic.sql)) | `supabase_mcp` `execute_sql` on `calldoc-dev` | **PASS** (`1` clinic, `1` doctor, `18` schedule rows, `3` patients, `2` appointments, `3` knowledge chunks) |
