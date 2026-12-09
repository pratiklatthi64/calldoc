import { useState } from "react";
import { CalendarIcon, PhoneIcon, UserIcon } from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import {
  DEMO_APPOINTMENTS,
  DEMO_CLINIC,
  DEMO_PATIENTS,
  type AppointmentStatus,
  type DemoAppointment,
  type DemoPatient,
} from "../data/mockClinicData";

type DashboardTab = "appointments" | "patients";
type ViewState = "ready" | "loading" | "empty" | "error";

export function DashboardPage() {
  const [activeTab, setActiveTab] = useState<DashboardTab>("appointments");
  const [viewState, setViewState] = useState<ViewState>("ready");
  const [statusFilter, setStatusFilter] = useState<"all" | AppointmentStatus>("all");
  const [selectedAppointment, setSelectedAppointment] = useState<DemoAppointment>(
    DEMO_APPOINTMENTS[0],
  );
  const [selectedPatient, setSelectedPatient] = useState<DemoPatient>(DEMO_PATIENTS[0]);

  const filteredAppointments =
    statusFilter === "all"
      ? DEMO_APPOINTMENTS
      : DEMO_APPOINTMENTS.filter((appt) => appt.status === statusFilter);

  const patientAppointments = DEMO_APPOINTMENTS.filter(
    (appt) => appt.patientId === selectedPatient.id,
  );

  return (
    <section className="dashboard-container">
      <div className="workspace-header">
        <div>
          <h1>{DEMO_CLINIC.name}</h1>
          <p className="muted-text">
            {DEMO_CLINIC.doctorName} · {DEMO_CLINIC.specialty} · {DEMO_CLINIC.timezone}
          </p>
        </div>
        <div className="demo-pill" role="note">
          Demo Mode (UI-02) · Synthetic Data
        </div>
      </div>

      <div className="dashboard-toolbar">
        <div className="tab-group" role="tablist" aria-label="Dashboard sections">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "appointments"}
            className={`tab-btn ${activeTab === "appointments" ? "active" : ""}`}
            onClick={() => setActiveTab("appointments")}
          >
            <CalendarIcon />
            <span>Appointments ({DEMO_APPOINTMENTS.length})</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "patients"}
            className={`tab-btn ${activeTab === "patients" ? "active" : ""}`}
            onClick={() => setActiveTab("patients")}
          >
            <UserIcon />
            <span>Patients ({DEMO_PATIENTS.length})</span>
          </button>
        </div>

        <div className="state-controls">
          <label htmlFor="view-state-select">Preview state</label>
          <select
            id="view-state-select"
            value={viewState}
            onChange={(e) => setViewState(e.target.value as ViewState)}
          >
            <option value="ready">Ready (Synthetic Data)</option>
            <option value="loading">Loading</option>
            <option value="empty">Empty</option>
            <option value="error">Error</option>
          </select>
        </div>
      </div>

      {viewState === "loading" && (
        <div className="surface state-card" role="status" aria-live="polite">
          <h2>Loading clinic records...</h2>
          <p className="muted-text">Syncing schedule and patient directory.</p>
        </div>
      )}

      {viewState === "error" && (
        <div className="surface state-card state-error" role="alert">
          <h2>Unable to load clinic data</h2>
          <p className="muted-text">
            Could not reach the backend service. Check FastAPI and try again.
          </p>
          <button
            type="button"
            className="btn-primary"
            onClick={() => setViewState("ready")}
          >
            Retry
          </button>
        </div>
      )}

      {viewState === "empty" && (
        <div className="surface state-card">
          <h2>No records found</h2>
          <p className="muted-text">
            {activeTab === "appointments"
              ? "No appointments are scheduled for this filter yet."
              : "No patient records are available yet."}
          </p>
        </div>
      )}

      {viewState === "ready" && activeTab === "appointments" && (
        <div className="workspace-split">
          <div className="surface">
            <div className="section-header">
              <h2>Schedule</h2>
              <div className="filter-group">
                <label htmlFor="status-filter">Status</label>
                <select
                  id="status-filter"
                  value={statusFilter}
                  onChange={(e) =>
                    setStatusFilter(e.target.value as "all" | AppointmentStatus)
                  }
                >
                  <option value="all">All</option>
                  <option value="requested">Requested</option>
                  <option value="confirmed">Confirmed</option>
                  <option value="cancelled">Cancelled</option>
                  <option value="completed">Completed</option>
                  <option value="no_show">No Show</option>
                </select>
              </div>
            </div>

            {filteredAppointments.length === 0 ? (
              <p className="muted-text">No appointments match this status.</p>
            ) : (
              <ul className="schedule-list" aria-label="Appointments list">
                {filteredAppointments.map((appt) => (
                  <li key={appt.id}>
                    <button
                      type="button"
                      className={`schedule-row ${
                        selectedAppointment.id === appt.id ? "selected" : ""
                      }`}
                      onClick={() => setSelectedAppointment(appt)}
                    >
                      <div className="schedule-time tabular">
                        <strong>{appt.timeRange}</strong>
                        <span className="muted-text">{appt.dateLabel}</span>
                      </div>
                      <div className="schedule-patient">
                        <strong>{appt.patientName}</strong>
                        <span className="muted-text">{appt.reasonSummary}</span>
                      </div>
                      <div className="schedule-meta">
                        <StatusBadge status={appt.status} />
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <aside className="surface detail-panel" aria-label="Appointment detail">
            <div className="detail-top">
              <div>
                <h2>{selectedAppointment.patientName}</h2>
                <p className="muted-text tabular">{selectedAppointment.patientPhone}</p>
              </div>
              <StatusBadge status={selectedAppointment.status} />
            </div>

            <dl className="profile-details">
              <div>
                <dt>Date &amp; Time</dt>
                <dd className="tabular">
                  {selectedAppointment.dateLabel}, {selectedAppointment.timeRange}
                </dd>
              </div>
              <div>
                <dt>Channel</dt>
                <dd className="capitalize">{selectedAppointment.bookingSource}</dd>
              </div>
              <div>
                <dt>Visit Note</dt>
                <dd>{selectedAppointment.reasonSummary}</dd>
              </div>
            </dl>

            <div className="evidence-box">
              <h3>
                <PhoneIcon />
                <span>Linked Reception Evidence</span>
              </h3>
              <ul className="transcript-list">
                {selectedAppointment.receptionTranscript.map((line, idx) => (
                  <li key={idx}>{line}</li>
                ))}
              </ul>
            </div>
          </aside>
        </div>
      )}

      {viewState === "ready" && activeTab === "patients" && (
        <div className="workspace-split">
          <div className="surface">
            <h2>Patient Directory</h2>
            <ul className="patient-list">
              {DEMO_PATIENTS.map((patient) => (
                <li key={patient.id}>
                  <button
                    type="button"
                    className={`patient-item-btn ${
                      selectedPatient.id === patient.id ? "selected" : ""
                    }`}
                    onClick={() => setSelectedPatient(patient)}
                  >
                    <strong>{patient.fullName}</strong>
                    <span className="muted-text tabular">{patient.phone}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div className="surface">
            <h2>Patient Profile</h2>
            <dl className="profile-details">
              <div>
                <dt>Full Name</dt>
                <dd>{selectedPatient.fullName}</dd>
              </div>
              <div>
                <dt>Phone</dt>
                <dd className="tabular">{selectedPatient.phone}</dd>
              </div>
              <div>
                <dt>Email</dt>
                <dd>{selectedPatient.email ?? "Not provided"}</dd>
              </div>
            </dl>

            <h3>Appointment History ({patientAppointments.length})</h3>
            {patientAppointments.length === 0 ? (
              <p className="muted-text">No appointments for this patient.</p>
            ) : (
              <ul className="compact-list">
                {patientAppointments.map((appt) => (
                  <li key={appt.id} className="compact-list-item">
                    <span>
                      <strong className="tabular">{appt.dateLabel} · {appt.timeRange}</strong> — {appt.reasonSummary}
                    </span>
                    <StatusBadge status={appt.status} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
