# Agent Tools & Workflow Boundaries — CallDoc

> **Status:** Draft — Initialization Phase (Pending Team Approval)

## 1. Purpose

This document defines the design principles, autonomy boundaries, state management, and tool-access rules for CallDoc's **Agentic AI (`LangGraph + LangChain`)** and **Voice AI (`Sarvam AI`)** components in `agentic-ai/`.

> **Note:** Concrete LangGraph nodes, prompt templates, and tool schemas are intentionally omitted until the team approves the reception workflows and API contracts.

---

## 2. Architectural Principles

1. **Bounded Autonomy:**
   - The agent must have a clearly defined scope (clinic reception, triage/routing, appointment coordination, FAQ retrieval).
   - It must **never** have direct, unrestricted access to the database, filesystem, shell, or raw third-party credentials.
2. **Typed, Validated Tool Interfaces:**
   - Every tool exposed to LangChain/LangGraph must have a strict input schema (e.g., Pydantic) and execute through validated backend service functions.
3. **Prefer Simplicity First:**
   - Start with a single well-scoped LangGraph state machine before introducing multi-agent orchestration, unless distinct responsibilities require separate graphs.
4. **Human-in-the-Loop & Escalation:**
   - Define clear fallback/escalation paths to human clinic staff when confidence is low, intent is ambiguous, or a medical emergency is detected.
5. **Honest Verification & Auditability:**
   - Never claim an appointment is booked or an email (via Resend) is sent until the authoritative backend/service confirms success.
   - Log tool invocations, outcomes, timeouts, and failures for debugging and auditability.

---

## 3. Planned Integration Touchpoints

- **Voice AI (`Sarvam AI`):** Handles speech-to-text (STT) and text-to-speech (TTS) for voice interactions, feeding normalized text/events into the backend and LangGraph workflow.
- **Core Engine (`C++ via pybind11`):** Called by backend services (not directly by raw LLM code) for deterministic scheduling/optimization checks.
- **Database (`Supabase PostgreSQL + pgvector`):** Accessed via backend service tools for clinic knowledge retrieval and validated appointment state changes.
- **Email (`Resend`):** Triggered via backend notification tools with idempotency guards for confirmations/follow-ups.

---

## 4. Decisions Requiring Team Approval

1. **Agent Topology:** Single LangGraph reception agent vs. specialized sub-graphs (e.g., scheduling vs. FAQ/triage).
2. **Checkpointing / State Persistence:** In-memory for MVP vs. PostgreSQL-backed LangGraph checkpointer.
3. **LLM Provider & Model:** Which LLM(s) will power LangChain/LangGraph nodes and fallback behavior.
4. **Guardrails & Escalation Triggers:** Exact rules for handing off calls to human receptionists and handling emergency keywords.
5. **Confirmation Policy:** Which actions can be executed autonomously vs. requiring staff confirmation.
