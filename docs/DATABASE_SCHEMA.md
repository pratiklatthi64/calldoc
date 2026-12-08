# Database Schema & Data Design — CallDoc

> **Status:** Draft — Initialization Phase (Pending Team Approval)

## 1. Purpose

This document defines the data design principles, persistence boundaries, migration workflow, and vector storage guidelines for **CallDoc** using **Supabase PostgreSQL + pgvector**.

> **Note:** Concrete tables, columns, and SQL migrations are intentionally omitted until the team approves the domain model and clinic data requirements.

---

## 2. Agreed Technology & Role

- **Database:** Supabase PostgreSQL
- **Vector Extension:** `pgvector` (for semantic search, FAQ/clinic knowledge retrieval, or call/transcript embeddings)
- **Location:** All SQL schemas, migrations, and seed scripts belong in `database/`.

---

## 3. Data Design Principles

1. **Database-Enforced Integrity:** Use primary keys, foreign keys, `NOT NULL`, `UNIQUE`, and `CHECK` constraints in PostgreSQL rather than relying solely on application-level checks.
2. **Sensitive Data Minimization:** Clinic and patient-related data (names, phone numbers, emails, call transcripts) must be minimized, scoped appropriately, and never logged in plaintext in debug outputs.
3. **Safe Migrations:** All schema changes must be versioned as forward migrations with documented rollback/recovery considerations. Never run destructive migrations without explicit team approval.
4. **Index Around Real Queries:** Add B-tree, partial, or `pgvector` indexes (e.g., HNSW or IVFFlat) based on actual query patterns rather than speculative indexing.
5. **Single Source of Truth:** FastAPI (and any authorized backend services) reads/writes through validated data access layers; the frontend never connects directly to PostgreSQL with privileged credentials.

---

## 4. Decisions Requiring Team Approval

1. **Core Domain Entities:** Exact entity list and relationships (e.g., clinics, doctors/providers, patients, appointments, call sessions, transcripts, email logs, knowledge base chunks).
2. **Data Access Layer in FastAPI:** `supabase-py` client vs. `SQLAlchemy` / `asyncpg` / `psycopg` direct connection, and migration tool (Supabase CLI migrations vs. Alembic).
3. **Row-Level Security (RLS):** Whether access control is enforced via Supabase RLS policies, FastAPI service-role authorization, or both.
4. **Embedding Model & Dimensions:** Which embedding model will populate `pgvector` columns and its fixed vector dimension (e.g., 1536, 768, etc.).
5. **Data Retention & Privacy Policy:** Retention period for call recordings/transcripts and PII handling rules.
