# CallDoc Frontend — Simple Guide (`UI-01`)

Think of the **Frontend (`frontend/`)** as the **website screens** that patients and doctors see in their browser.

- **Important rule:** The website **never** talks directly to the database or holds secret passwords. It only talks to our FastAPI server (`VITE_API_BASE_URL`).

---

## What Each File Does (and Why We Built It)

### Configuration & Build Files
- **`package.json`:** Lists the frontend tools (`react`, `react-dom`, `react-router-dom`, `vite`, `typescript`, `vitest`) and commands (`dev`, `build`, `test`, `typecheck`).
- **`tsconfig.json`:** Turns on strict TypeScript checks so typos and type bugs are caught before the app runs.
- **`vite.config.ts`:** Configures Vite (fast dev server & bundler) and Vitest (our test runner).
- **`.env.example`:** Shows the non-secret `VITE_API_BASE_URL` setting. Never put private keys in `VITE_*` variables because browsers can see them.
- **`index.html`:** The main HTML page where React mounts.

### Source Code (`src/`)
- **`src/main.tsx`:** Starts React and loads `src/styles/global.css`.
- **`src/App.tsx`:** Sets up the navigation bar and page routes (`/` Home, `/book` Patient Booking, `/dashboard` Doctor Dashboard).
- **`src/config/env.ts`:** Reads `VITE_API_BASE_URL` safely with a local default (`http://127.0.0.1:8000`).
- **`src/styles/global.css`:** Clean, accessible styling with clear keyboard focus outlines.
- **`src/pages/HomePage.tsx`:** Landing page linking to the Patient Booking and Doctor Dashboard routes.
- **`src/pages/BookingPlaceholderPage.tsx`:** Reserved route for `UI-04` (Patient Web Booking).
- **`src/pages/DashboardPlaceholderPage.tsx`:** Reserved route for `UI-02` / `UI-03` (Doctor Dashboard).
- **`src/App.test.tsx`:** Automated Vitest tests checking that navigation and routes render properly.

---

## Commands (Run inside `frontend/`)

```powershell
npm run dev       # Start local dev server
npm run typecheck # Run TypeScript compiler check
npm run build     # Typecheck + build production bundle into dist/
npm test          # Run Vitest unit tests
```
