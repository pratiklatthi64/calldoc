# CallDoc FastAPI Backend — Simple Guide (`API-01` to `API-03`)

Imagine CallDoc is a **busy clinic**.  
If the website (React) or the AI receptionist (LangGraph) wants to check appointments or save patient info, they **cannot** walk straight into the clinic's filing cabinet (the database) by themselves — that would be unsafe!

Instead, **FastAPI is the clinic's front-desk manager**. Every request goes through FastAPI first. FastAPI checks the rules, talks to the database safely, and gives back a neat, predictable answer.

---

## 1. What Each File Does (and Why We Built It)

### `requirements.txt` — **The Shopping List**
- **What it is:** A list of Python tools our backend needs (`fastapi`, `uvicorn`, `pydantic-settings`, `supabase`, `pytest`, `httpx`).
- **Why we need it:** So Developer 2 and Developer 3 can install the exact same tools on their laptops with one command.
- **Note about `.venv/`:** `.venv` is a private toolbox folder on your laptop just for this project. It is ignored by Git so we don't upload thousands of downloaded tool files to GitHub.

---

### `app/` — **The Front-Desk Manager's Office**

#### `app/__init__.py`
- **What it is:** A tiny marker file that tells Python: *"Everything inside `app/` belongs together as one package."*

#### `app/config.py` — **The Secret Locker Reader**
- **What it does:** Reads secret keys and settings (like `SUPABASE_URL` and `SUPABASE_SECRET_KEY`) from your private `.env` file.
- **Why we need it:** So we **never** write passwords or API keys directly inside our code where anyone on GitHub could see them.

#### `app/logging_config.py` — **The Security Camera / Notebook**
- **What it does:** Sets up a clean format for printing messages about what the server is doing (`time | level | module | message`).
- **Why we need it:** When something goes wrong later, logs help us see *what* happened and *when* — without printing patient secrets.

#### `app/errors.py` — **The Polite Problem-Explainer**
- **What it does:** Whenever something breaks (for example, someone visits a page that doesn't exist `404`, sends bad data `422`, or hits an unexpected bug `500`), it always replies in the exact same neat format:
  ```json
  {
    "error": {
      "code": "NOT_FOUND",
      "message": "Not Found"
    }
  }
  ```
- **Why we need it:** So the React website and AI agent never get messy crash pages — they always get a clear, predictable JSON message.

#### `app/main.py` — **The Front Door**
- **What it does:** Starts the FastAPI app, turns on logging and error handling, and opens our first endpoint: `GET /health`.
- **Why we need it:** Visiting `/health` is like asking the server *"Are you awake?"* and getting back `{"status": "ok"}`.

---

### `app/db/` — **The Filing Cabinet Helper**

#### `app/db/__init__.py`
- **What it is:** Marks `app/db/` as a Python sub-package.

#### `app/db/client.py` — **The Keycard Checker**
- **What it does:** Checks that `SUPABASE_URL` and `SUPABASE_SECRET_KEY` exist, then creates a server-only connection to Supabase. If keys are missing, it raises a clear error without leaking any secret text.
- **Why we need it:** Keeps all database connection setup in one safe place.

#### `app/db/repositories.py` — **The Librarian (`ClinicRepository`)**
- **What it does:** Knows how to ask Supabase for clinic data (`list_clinics`, `create_clinic`, `delete_clinic`).
- **Why we need it:** Our web routes (`main.py`) shouldn't write raw database queries directly. Having a "librarian" keeps database code neat, reusable, and easy to test.

---

### `tests/` — **The Safety Inspectors**

#### `tests/test_health.py`
- Checks that `GET /health` replies with `200 OK`.
- Checks that visiting a fake URL returns `404` in our standard `{"error": ...}` format.

#### `tests/test_repository.py`
- Checks that missing Supabase keys raise a safe `SupabaseConfigError` without leaking secrets.
- Checks `ClinicRepository` read/create behavior using a pretend (mock) database.
- Includes a live Supabase test (`test_live_supabase_clinic_roundtrip`) that automatically runs if your `.env` has real `calldoc-dev` keys, and skips safely if `.env` is not set up yet.

---

## 2. Tests Run & Verified

Command run inside `backend/fastapi/`:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Result: **4 passed, 1 skipped** (`test_live_supabase_clinic_roundtrip` skipped because `.env` has no live keys yet).

---

## 3. How to Run the Server Locally

```powershell
cd "C:\Users\ASUS\Documents\PPS PROJECT\calldoc\backend\fastapi"
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```
Then open `http://127.0.0.1:8000/health` in your browser!
