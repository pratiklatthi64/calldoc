import { useState } from "react";
import { CalendarIcon, ShieldCheckIcon } from "../components/Icons";
import { DEMO_AVAILABLE_SLOTS, DEMO_CLINIC } from "../data/mockClinicData";

export function BookingPlaceholderPage() {
  const [selectedDate, setSelectedDate] = useState("2026-12-10");
  const [selectedSlot, setSelectedSlot] = useState<string>(DEMO_AVAILABLE_SLOTS[1]);

  return (
    <section className="dashboard-container">
      <div className="workspace-header">
        <div>
          <h1>Book an Appointment</h1>
          <p className="muted-text">
            {DEMO_CLINIC.name} · {DEMO_CLINIC.doctorName} ({DEMO_CLINIC.specialty})
          </p>
        </div>
        <div className="demo-pill" role="note">
          Booking Preview · Live API pending UI-04
        </div>
      </div>

      <div className="workspace-split">
        <div className="surface">
          <h2>1. Choose Date &amp; Time</h2>
          <div className="form-field">
            <label htmlFor="booking-date">Preferred date</label>
            <input
              id="booking-date"
              type="date"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
            />
          </div>

          <p className="field-label">Available 15-minute slots ({DEMO_CLINIC.timezone})</p>
          <div className="slot-grid" role="radiogroup" aria-label="Available time slots">
            {DEMO_AVAILABLE_SLOTS.map((slot) => (
              <button
                key={slot}
                type="button"
                role="radio"
                aria-checked={selectedSlot === slot}
                className={`slot-pill tabular ${selectedSlot === slot ? "selected" : ""}`}
                onClick={() => setSelectedSlot(slot)}
              >
                <CalendarIcon />
                <span>{slot}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="surface">
          <h2>2. Patient Details</h2>
          <form className="booking-form" onSubmit={(e) => e.preventDefault()}>
            <div className="form-field">
              <label htmlFor="patient-name">Full name</label>
              <input id="patient-name" type="text" placeholder="e.g. Asha Sharma" />
            </div>
            <div className="form-field">
              <label htmlFor="patient-phone">Phone number</label>
              <input id="patient-phone" type="tel" placeholder="+91 98765 43210" />
            </div>
            <div className="form-field">
              <label htmlFor="patient-email">Email (optional, for confirmation)</label>
              <input id="patient-email" type="email" placeholder="asha@example.com" />
            </div>
            <div className="form-field">
              <label htmlFor="visit-reason">Brief visit reason (optional)</label>
              <input id="visit-reason" type="text" placeholder="Routine checkup or follow-up" />
            </div>

            <div className="summary-strip">
              <ShieldCheckIcon />
              <span>
                Selected: <strong className="tabular">{selectedDate} at {selectedSlot}</strong>
              </span>
            </div>

            <button type="button" className="btn-primary" disabled>
              Booking submits once FastAPI API-06 is connected (UI-04)
            </button>
          </form>
        </div>
      </div>
    </section>
  );
}
