import { Link } from "react-router-dom";
import { CalendarIcon, PhoneIcon, ShieldCheckIcon } from "../components/Icons";
import { DEMO_CLINIC } from "../data/mockClinicData";

export function HomePage() {
  return (
    <div className="home-split">
      <section className="home-hero">
        <h1>Clinic reception that answers every call and keeps your schedule clear.</h1>
        <p className="hero-lead">
          CallDoc coordinates patient phone calls, web bookings, and doctor
          schedules in one calm workspace—with deterministic slot rules and
          verified human handoff.
        </p>

        <div className="hero-actions">
          <Link className="btn-primary" to="/book">
            <CalendarIcon />
            <span>Book an appointment</span>
          </Link>
          <Link className="btn-secondary" to="/dashboard">
            <span>Open clinic dashboard</span>
          </Link>
        </div>

        <ul className="trust-list">
          <li>
            <ShieldCheckIcon />
            <span>Administrative scheduling only — clinical questions escalate to staff</span>
          </li>
          <li>
            <PhoneIcon />
            <span>Clinic line: {DEMO_CLINIC.phone} ({DEMO_CLINIC.timezone})</span>
          </li>
        </ul>
      </section>

      <aside className="evidence-panel" aria-label="Sample AI reception flow">
        <div className="evidence-header">
          <span className="live-dot" aria-hidden="true" />
          <strong>Sample Reception Trace</strong>
          <span className="muted-text">Voice AI → FastAPI → C++ Engine</span>
        </div>

        <ol className="trace-steps">
          <li>
            <span className="trace-label">Patient</span>
            <p>“I’d like to book tomorrow at 10:00 AM for a routine checkup.”</p>
          </li>
          <li>
            <span className="trace-label">Slot Verification</span>
            <p>Checked {DEMO_CLINIC.doctorName} · Thu, 10 Dec · 10:00 AM is open.</p>
          </li>
          <li>
            <span className="trace-label">Confirmation</span>
            <p>Patient confirmed “Yes” → Booking locked without double-booking.</p>
          </li>
        </ol>
      </aside>
    </div>
  );
}
