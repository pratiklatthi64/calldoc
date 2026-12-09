# Supabase Development Setup — CallDoc (`DB-01`)

> **Status:** Active Development Project (`calldoc-dev`)

## 1. Purpose

This document records the non-secret identifiers and local connection instructions for CallDoc's dedicated **development** Supabase project (`DB-01`).

---

## 2. Development Project Details (Non-Secret)

| Field | Value |
|---|---|
| **Project Name** | `calldoc-dev` |
| **Organization** | `pratiklatthi64's Org` (`kuvqgoyzbtkmbpgmpuwn`) |
| **Project Reference / ID** | `fgqxklrttozifodqbutu` |
| **Region** | `ap-south-1` (Mumbai) |
| **API URL** | `https://fgqxklrttozifodqbutu.supabase.co` |
| **Postgres Version** | `17` |
| **Status at Creation** | `ACTIVE_HEALTHY` |
| **`pgvector` (`vector`)** | Available (`v0.8.2`, to be enabled via migration in `DB-03`) |

---

## 3. Local Secret Setup (For All 3 Developers)

1. Copy `.env.example` at the repository root to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Fill in the secret values in `.env` using credentials shared via your team's private secret manager (or Supabase Dashboard → Project Settings → API / Database).
3. Verify `.env` is ignored by Git (`git status` must **not** list `.env`).

---

## 4. Security Rules

- **Never commit secrets:** `.env` files, database passwords, `service_role` / secret keys, and personal access tokens must never be committed to Git or pasted into prompts/screenshots.
- **Server-only privileged keys:** `SUPABASE_SECRET_KEY` and `DATABASE_URL` belong strictly to `backend/fastapi/` and `database/` migrations. `frontend/` and `agentic-ai/` must never hold privileged database credentials.
- **RLS required:** All tables exposed in the `public` schema must have Row-Level Security (RLS) enabled (`DB-04`).
- **Synthetic data only:** Use only synthetic/demo patient data in `calldoc-dev`.
