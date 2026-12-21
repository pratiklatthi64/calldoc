# Integrating Sarvam Inbuilt Voice AI (Samvaad) with CallDoc C++ Engine

CallDoc exposes five dedicated custom-tool endpoints under `/api/v1/sarvam-tools/*` that invoke the **C++ deterministic scheduling & conflict engine (`calldoc_cpp`)**, persist records in Supabase Postgres, and send booking confirmations + `.ics` calendar invites via Resend.

## 1. Expose FastAPI Publicly (Local Testing or Cloud Deploy)
Sarvam's cloud (`indus.sarvam.ai`) calls your FastAPI tools over HTTPS.
- Local tunnel example:
  `cloudflared tunnel --url http://127.0.0.1:8000`
- Production: deploy `backend/fastapi` (with compiled `calldoc_cpp`) to Render, Railway, or Google Cloud Run.

*(Optional security)* Set `SARVAM_TOOLS_SECRET` and `SARVAM_WEBHOOK_SECRET` in `.env`, then pass `X-Sarvam-Tool-Secret: <your-secret>` in Sarvam Custom Tool Headers.

## 2. Configure Custom Tools in Sarvam Samvaad (`indus.sarvam.ai`)
Replace old n8n URLs under **Tools -> Custom Tools** with `POST` requests to `<YOUR_PUBLIC_FASTAPI_URL>/api/v1/sarvam-tools/...`:

1. **`check_availability`** — `POST /api/v1/sarvam-tools/check-availability`
   - Body: `{"date": "YYYY-MM-DD"}`
   - Runs `CppSchedulingEngine.generate_slots(...)` and returns `available_slots`.

2. **`book_appointment`** — `POST /api/v1/sarvam-tools/book-appointment`
   - Body:
     ```json
     {
       "patient_name": "...",
       "patient_phone": "...",
       "patient_email": "...",
       "date": "YYYY-MM-DD",
       "slot_time": "10:00 AM",
       "reason_summary": "..."
     }
     ```
   - Blocks booking if any of the 6 compulsory fields is missing/invalid; runs `CppSchedulingEngine.assert_no_conflict(...)`; inserts into Supabase; sends Resend email + `.ics`; returns `appointment_id` and `google_calendar_url`.

3. **`reschedule_appointment`** — `POST /api/v1/sarvam-tools/reschedule-appointment`
   - Body: `{"patient_phone": "...", "date": "YYYY-MM-DD", "new_slot_time": "11:00 AM"}`
   - Runs `CppSchedulingEngine.assert_no_conflict(...)` and updates Supabase.

4. **`cancel_appointment`** — `POST /api/v1/sarvam-tools/cancel-appointment`
   - Body: `{"patient_phone": "...", "date": "YYYY-MM-DD"}`
   - Runs `CppSchedulingEngine.assert_transition_allowed(...)` and updates status to `cancelled`.

5. **`clinic_info`** — `POST /api/v1/sarvam-tools/clinic-info`
   - Body: `{"query": "..."}`
   - Returns verified clinic hours, doctor info, and knowledge facts from Supabase.

## 3. Post-Call Webhook & Website Widget
- **Webhook URL:** `POST <YOUR_PUBLIC_FASTAPI_URL>/api/v1/webhooks/sarvam`
  Verifies `Sarvam-Signature` + `Sarvam-Timestamp` (HMAC-SHA256) when `SARVAM_WEBHOOK_SECRET` is set, and surfaces recent calls under **Sarvam Inbuilt AI (Samvaad + C++)** on `/call`.
- **Website Widget:** Set `VITE_SARVAM_WIDGET_URL` and `VITE_SARVAM_AGENT_ID` from **Deploy with Code -> Embed** in Samvaad, or paste your Agent ID directly on `/call`.
