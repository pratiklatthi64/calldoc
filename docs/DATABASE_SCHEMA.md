# Database Schema & Data Design — CallDoc (`DB-02`)

> **Status:** Proposed v1 Data Model — Pending Team Approval before `DB-03` Migration

## 1. Purpose

This document defines the first-version (v1) relational and vector data model, entity relationships, concurrency safeguards, and privacy boundaries for **CallDoc** using **Supabase PostgreSQL + pgvector**.

---

## 2. Agreed Technology & Standards

- **Database:** Supabase PostgreSQL (Postgres 17 on `calldoc-dev`)
- **Vector Extension:** `pgvector` (`vector` v0.8.2) for authorized clinic knowledge retrieval
- **Concurrency Extension:** `btree_gist` for PostgreSQL exclusion constraints preventing overlapping appointments
- **Primary Keys:** `UUID` (`gen_random_uuid()`) across all domain tables
- **Timestamps:** `TIMESTAMPTZ` (stored in UTC; clinic local time zone stored on `clinics.timezone`)
- **Location:** SQL migrations and policies live in `database/`

---

## 3. Entity-Relationship Overview

```mermaid
erDiagram
    clinics ||--o{ doctors : has
    clinics ||--o{ patients : registers
    clinics ||--o{ clinic_knowledge_chunks : owns
    clinics ||--o{ call_logs : receives
    clinics ||--o{ audit_events : records

    doctors ||--o{ doctor_schedules : defines
    doctors ||--o{ appointments : assigned_to

    patients ||--o{ appointments : books
    patients ||--o{ call_logs : initiates

    appointments ||--o{ notifications : triggers
    call_logs ||--o{ agent_tasks : spawns
```

---

## 4. Proposed v1 Entities (Minimal MVP Scope)

### 4.1 `clinics`
- **Purpose:** Clinic configuration (MVP: 1 clinic, 1 clinic phone number).
- **Required fields:** `id` (PK), `name`, `phone_number`, `timezone` (e.g., `Asia/Kolkata`), `created_at`, `updated_at`.

### 4.2 `doctors`
- **Purpose:** Doctor profile linked to a clinic (MVP: 1 doctor).
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `full_name`, `specialty`, `default_slot_minutes`, `is_active`, `created_at`, `updated_at`.

### 4.3 `doctor_schedules`
- **Purpose:** Recurring weekly working hours and breaks used by the C++ engine to generate candidate slots.
- **Required fields:** `id` (PK), `doctor_id` (FK -> `doctors.id`), `day_of_week` (`0–6`), `start_time` (`TIME`), `end_time` (`TIME`), `is_available` (boolean, distinguishes working windows from breaks), `created_at`.

### 4.4 `patients`
- **Purpose:** Minimal patient contact record (synthetic/demo data only during development).
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `full_name`, `phone`, `email` (nullable), `created_at`, `updated_at`.
- **Minimization rule:** Do not store unnecessary clinical history or sensitive identifiers in v1.

### 4.5 `appointments`
- **Purpose:** Source of truth for booked, cancelled, or completed clinic appointments.
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `doctor_id` (FK -> `doctors.id`), `patient_id` (FK -> `patients.id`), `starts_at` (`TIMESTAMPTZ`), `ends_at` (`TIMESTAMPTZ`), `status`, `booking_source` (`web` | `voice` | `staff`), `idempotency_key` (`UNIQUE`, nullable for manual staff edits), `reason_summary` (short administrative reason), `created_at`, `updated_at`.
- **Double-booking protection:** PostgreSQL `EXCLUDE USING gist (doctor_id WITH =, tstzrange(starts_at, ends_at) WITH &&) WHERE (status IN ('requested', 'confirmed'))` plus `CHECK (ends_at > starts_at)`.

### 4.6 `call_logs`
- **Purpose:** Tracks inbound/outbound AI reception voice or chat sessions.
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `patient_id` (FK -> `patients.id`, nullable until identified), `channel` (`voice` | `web`), `status`, `escalated_to_staff` (boolean), `summary` (short non-diagnostic summary), `started_at`, `ended_at` (nullable).

### 4.7 `agent_tasks`
- **Purpose:** Tracks bounded LangGraph workflow tasks and staff handoffs.
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `call_log_id` (FK -> `call_logs.id`, nullable), `intent`, `status`, `payload` (`JSONB`), `created_at`, `updated_at`.

### 4.8 `notifications`
- **Purpose:** Tracks email (Resend) and dashboard notifications with retry safety.
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `appointment_id` (FK -> `appointments.id`, nullable), `channel` (`email` | `dashboard`), `recipient`, `status` (`pending` | `sent` | `failed`), `provider_message_id` (nullable), `idempotency_key` (`UNIQUE`), `created_at`.

### 4.9 `clinic_knowledge_chunks` (`pgvector`)
- **Purpose:** Stores approved clinic FAQ/policy text and embeddings for grounded RAG retrieval.
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `title`, `content`, `embedding` (`vector(N)` — dimension pending decision), `created_at`.

### 4.10 `audit_events`
- **Purpose:** Append-only audit trail for consequential state changes (booking, cancellation, rescheduling, escalation, policy changes).
- **Required fields:** `id` (PK), `clinic_id` (FK -> `clinics.id`), `actor_type` (`patient` | `staff` | `agent` | `system`), `actor_id` (nullable), `action`, `entity_type`, `entity_id`, `metadata` (`JSONB`), `created_at`.

---

## 5. Data Design & Security Principles

1. **Database-Enforced Integrity:** Foreign keys, `CHECK` constraints, `UNIQUE` idempotency keys, and `GIST` exclusion constraints live in PostgreSQL.
2. **RLS on All Exposed Tables:** Every table in `public` must have Row-Level Security (RLS) enabled (`DB-04`).
3. **Server-Only Privileged Access:** `frontend/` and `agentic-ai/` never hold `DATABASE_URL` or `SUPABASE_SECRET_KEY`.
4. **Index Around Real Queries:** Add indexes for `(doctor_id, starts_at)`, `(clinic_id, status)`, `(patient_id)`, and `pgvector` HNSW/IVFFlat once query patterns are confirmed.

---

## 6. Approved v1 Decisions (For `DB-03`)

1. **Appointment Status Enum (`appointments.status`):** `requested`, `confirmed`, `cancelled`, `completed`, `no_show`.
2. **Embedding Dimensions (`clinic_knowledge_chunks.embedding`):** `vector(1536)` with HNSW cosine index.
3. **Patient Uniqueness Rule:** Partial unique index on `(clinic_id, phone) WHERE deleted_at IS NULL`.
4. **Migration Tool:** SQL migrations stored in `database/migrations/` and applied via `supabase_mcp` (`apply_migration`).
5. **Retention & Deletion Approach:** Soft-delete (`deleted_at TIMESTAMPTZ`) on `patients` so historical appointments and audit logs remain intact.
