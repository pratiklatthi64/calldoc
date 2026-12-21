import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import { ChatWidget } from "./components/ChatWidget";
import { BrandMarkIcon, MicIcon } from "./components/Icons";
import { DEMO_CLINIC } from "./data/mockClinicData";
import { BookingPage } from "./pages/BookingPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HomePage } from "./pages/HomePage";
import { VoiceCallPage } from "./pages/VoiceCallPage";

export function AppRoutes() {
  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header-inner">
          <Link className="app-brand" to="/">
            <BrandMarkIcon />
            <span>CallDoc</span>
          </Link>

          <nav className="app-nav" aria-label="Primary navigation">
            <NavLink end to="/">
              Home
            </NavLink>
            <NavLink to="/call">Live Voice Call</NavLink>
            <NavLink to="/book">Book Appointment</NavLink>
            <NavLink to="/dashboard">Dashboard</NavLink>
          </nav>

          <Link className="btn-header-cta" to="/call">
            <MicIcon />
            <span>Start Voice Demo</span>
          </Link>
        </div>
      </header>

      <main className="app-main">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/call" element={<VoiceCallPage />} />
          <Route path="/book" element={<BookingPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
        </Routes>
      </main>

      <footer className="app-footer">
        <div className="app-footer-inner">
          <div className="footer-brand-col">
            <div className="footer-brand">
              <BrandMarkIcon />
              <span>CallDoc</span>
            </div>
            <p className="footer-note">
              Clinic voice reception and deterministic appointment scheduling for{" "}
              {DEMO_CLINIC.name} ({DEMO_CLINIC.timezone}).
            </p>
          </div>

          <div className="footer-cols">
            <div>
              <h3>Product</h3>
              <ul>
                <li>
                  <Link to="/call">AI Voice Reception</Link>
                </li>
                <li>
                  <Link to="/book">Patient Self-Booking</Link>
                </li>
                <li>
                  <Link to="/dashboard">Doctor Console</Link>
                </li>
              </ul>
            </div>
            <div>
              <h3>Safety &amp; Rules</h3>
              <ul>
                <li>Deterministic C++ slot validation</li>
                <li>Double-booking GIST exclusion</li>
                <li>Strict clinical escalation guardrails</li>
              </ul>
            </div>
          </div>
        </div>
      </footer>

      <ChatWidget />
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
