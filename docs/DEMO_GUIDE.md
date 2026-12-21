# CallDoc — Clean Setup Guide & Live Demo Rehearsal Script (`INT-04`)

> **Status:** Integration Verified Offline — Ready for Team Live Demo Rehearsal (once `.env` keys & `calldoc_cpp` binary are present)

## 1. Frozen MVP Demo Scope

- **Clinic & Doctor:** `CallDoc Demo Clinic` (`+918041239000`, `Asia/Kolkata`) · `Dr. Meera Nair` (15-min slots, Mon–Sat `09:00–13:00` & `14:00–18:00`, seeded via `database/seeds/001_demo_clinic.sql`).
- **Data Policy:** Synthetic/demo patient data only (`Asha Sharma`, `Ravi Kumar`, `Priya Patel`).
- **Channels:** Web Booking (`/book`), Doctor Dashboard (`/dashboard`), Exotel Voicebot + Sarvam AI (`/ws/exotel`), and Resend Email + Dashboard Notifications (`NOTIFY-01`).

---

## 2. Clean Setup From Scratch

### Step A — Environment Secrets (Local Only, Never Committed)
```powershell
cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc"
Copy-Item .env.example .env
```
Fill `.env` with:
- `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `DATABASE_URL` (`calldoc-dev`)
- `SARVAM_API_KEY`, `RESEND_API_KEY`, `LLM_API_KEY` (and optional `LANGSMITH_API_KEY`)
- `CALLDOC_AGENT_TOKEN=agent-demo-token`

### Step B — Build C++ Engine (`backend/cpp-engine/`, on a CMake + C++17 machine)
```powershell
cmake -S backend/cpp-engine -B backend/cpp-engine/build -A x64
cmake --build backend/cpp-engine/build --config Release
ctest --test-dir backend/cpp-engine/build -C Release --output-on-failure
```

### Step C — Install Python & Frontend Dependencies
```powershell
# FastAPI
cd backend/fastapi
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Agentic AI
cd ..\..\agentic-ai
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Frontend
cd ..\frontend
npm install
```

---

## 3. Running All Verification Suites

```powershell
# 1. FastAPI unit & endpoint tests
cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc\backend\fastapi"
.\.venv\Scripts\python.exe -m pytest -v

# 2. Agentic AI, RAG, Summary & Voice Adapter tests
cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc\agentic-ai"
.\.venv\Scripts\python.exe -m pytest -p no:langsmith -v

# 3. Cross-module integration tests (INT-01..INT-03)
cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc"
.\backend\fastapi\.venv\Scripts\python.exe -m pytest tests/ -v

# 4. Frontend typecheck, build & tests
cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc\frontend"
npm run typecheck
npm run build
npm test
```

---

## 4. Starting Services for Live Demo

1. **Terminal 1 — FastAPI Server:**
   ```powershell
   cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc\backend\fastapi"
   .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
   ```
   Verify `http://127.0.0.1:8000/health` returns `{"status": "ok"}`.

2. **Terminal 2 — Frontend (or Vercel URL):**
   ```powershell
   cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc\frontend"
   npm run dev -- --port 5173
   ```
   Open `http://localhost:5173/`.

3. **Terminal 3 — Public WebSocket Tunnel for Exotel:**
   ```powershell
   ngrok http 8000
   ```
   Paste `wss://<your-ngrok-domain>/ws/exotel` into Exotel App Bazaar’s **Voicebot Applet** mapped to your ExoPhone.

---

## 5. Live Demo Rehearsal Script (3–4 Minutes)

1. **Show Doctor Dashboard (`/dashboard`):** Point out existing schedule & synthetic clinic records.
2. **Web Booking (`/book`):** Pick `2026-12-10`, select an open slot, enter synthetic details, check confirmation, and click **Confirm booking**. Refresh `/dashboard` to show the new appointment and Resend email confirmation.
3. **Exotel Voice Call:** Call your ExoPhone -> AI greets immediately -> ask for availability -> book a slot -> confirm `"yes"` -> refresh `/dashboard` to show the voice-booked appointment alongside the web booking.
4. **Safety Guardrail Demo:** Ask a clinical question (*"Which medicine should I take for fever?"*) -> show polite refusal + staff escalation.

---

## 6. Release Candidate Checklist (Before `git tag`)

- [ ] `.env` populated and tested live against `calldoc-dev`, Resend, and Sarvam AI (`INT-01` & `INT-02` live).
- [ ] Compiled `calldoc_cpp` verified in FastAPI runtime on the demo machine.
- [ ] All 4 test suites pass with zero failures.
- [ ] Full team reviews the live rehearsal before tagging `v0.1.0-rc1` on `develop` / `main`.
