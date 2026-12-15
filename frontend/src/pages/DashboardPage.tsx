import { useCallback, useEffect, useState } from "react";
import {
  ApiClientError,
  fetchAppointments,
  fetchClinicContext,
  fetchPatients,
  updateAppointmentStatus,
  type ApiAppointment,
  type ApiPatient,
  type ClinicContext,
} from "../api/calldocApi";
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
type DataMode = "live" | "demo";

function formatUtcRange(startsAt: string, endsAt: string, timeZone: string): string {
  try {
    const startDt = new Date(startsAt);
    const endDt = new Date(endsAt);
    const datePart = new Intl.DateTimeFormat("en-IN", {
      weekday: "short",
      day: "2-digit",
      month: "short",
      timeZone,
    }).format(startDt);
    const timeFmt = new Intl.DateTimeFormat("en-IN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
      timeZone,
    });
    return `${datePart} · ${timeFmt.format(startDt)} – ${timeFmt.format(endDt)}`;
  } catch {
    return `${startsAt} – ${endsAt}`;
  }
}

export function DashboardPage() {
  const [dataMode, setDataMode] = useState<DataMode>("live");
  const [activeTab, setActiveTab] = useState<DashboardTab>("appointments");
  const [statusFilter, setStatusFilter] = useState<"all" | AppointmentStatus>("all");

  const [clinic, setClinic] = useState<ClinicContext | null>(null);
  const [liveAppointments, setLiveAppointments] = useState<ApiAppointment[]>([]);
  const [livePatients, setLivePatients] = useState<ApiPatient[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const [selectedLiveAppt, setSelectedLiveAppt] = useState<ApiAppointment | null>(null);
  const [selectedLivePatient, setSelectedLivePatient] = useState<ApiPatient | null>(null);

  const [selectedDemoAppt, setSelectedDemoAppt] = useState<DemoAppointment>(
    DEMO_APPOINTMENTS[0],
  );
  const [selectedDemoPatient, setSelectedDemoPatient] = useState<DemoPatient>(
    DEMO_PATIENTS[0],
  );

  const loadLiveDashboard = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const ctx = await fetchClinicContext();
      setClinic(ctx);
      const [appts, pts] = await Promise.all([
        fetchAppointments(ctx.clinicId),
        fetchPatients(ctx.clinicId),
      ]);
      setLiveAppointments(appts);
      setLivePatients(pts);
      setSelectedLiveAppt((prev) =>
        prev ? appts.find((a) => a.id === prev.id) ?? appts[0] ?? null : appts[0] ?? null,
      );
      setSelectedLivePatient((prev) =>
        prev ? pts.find((p) => p.id === prev.id) ?? pts[0] ?? null : pts[0] ?? null,
      );
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? `${err.code}: ${err.message}`
          : "Unable to connect to FastAPI backend. Start uvicorn or switch to Demo Preview.";
      setErrorMsg(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (dataMode === "live") {
      void loadLiveDashboard();
    } else {
      setLoading(false);
      setErrorMsg(null);
    }
  }, [dataMode, loadLiveDashboard]);

  const handleStatusUpdate = async (
    appointmentId: string,
    targetStatus: AppointmentStatus,
  ) => {
    if (!clinic) {
      return;
    }
    setActionBusy(true);
    setErrorMsg(null);
    try {
      await updateAppointmentStatus(clinic.clinicId, appointmentId, targetStatus);
      await loadLiveDashboard();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError
          ? `${err.code}: ${err.message}`
          : "Failed to update appointment status.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const patientLookup = new Map(livePatients.map((p) => [p.id, p]));

  const filteredDemoAppointments =
    statusFilter === "all"
      ? DEMO_APPOINTMENTS
      : DEMO_APPOINTMENTS.filter((appt) => appt.status === statusFilter);

  const filteredLiveAppointments =
    statusFilter === "all"
      ? liveAppointments
      : liveAppointments.filter((appt) => appt.status === statusFilter);

  const activeClinicName =
    dataMode === "live" && clinic ? clinic.clinicName : DEMO_CLINIC.name;
  const activeDoctorName =
    dataMode === "live" && clinic ? clinic.doctorName : DEMO_CLINIC.doctorName;
  const activeTimezone =
    dataMode === "live" && clinic ? clinic.timezone : DEMO_CLINIC.timezone;

  const kpiSource = dataMode === "live" ? liveAppointments : DEMO_APPOINTMENTS;
  const confirmedCount = kpiSource.filter((a) => a.status === "confirmed").length;
  const requestedCount = kpiSource.filter((a) => a.status === "requested").length;
  const voiceCount = kpiSource.filter((a) => a.bookingSource === "voice").length;

  return (
    <section className="dashboard-container">
      <div className="workspace-header">
        <div>
          <h1>{activeClinicName}</h1>
          <p className="muted-text">
            {activeDoctorName} · {activeTimezone}
          </p>
        </div>
        <div className="mode-switch">
          <label htmlFor="data-mode-select">Source</label>
          <select
            id="data-mode-select"
            value={dataMode}
            onChange={(e) => setDataMode(e.target.value as DataMode)}
          >
            <option value="live">Live FastAPI (UI-03)</option>
            <option value="demo">Demo Preview (Synthetic)</option>
          </select>
        </div>
      </div>

      <div className="kpi-strip" aria-label="Appointment summary metrics">
        <div className="kpi-card">
          <span className="kpi-label">Total Appointments</span>
          <span className="kpi-value tabular">{kpiSource.length}</span>
        </div>
        <div className="kpi-card is-confirmed">
          <span className="kpi-label">Confirmed</span>
          <span className="kpi-value tabular">{confirmedCount}</span>
        </div>
        <div className="kpi-card is-requested">
          <span className="kpi-label">Requested</span>
          <span className="kpi-value tabular">{requestedCount}</span>
        </div>
        <div className="kpi-card is-voice">
          <span className="kpi-label">Voice AI Booked</span>
          <span className="kpi-value tabular">{voiceCount}</span>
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
            <span>
              Appointments (
              {dataMode === "live" ? liveAppointments.length : DEMO_APPOINTMENTS.length})
            </span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "patients"}
            className={`tab-btn ${activeTab === "patients" ? "active" : ""}`}
            onClick={() => setActiveTab("patients")}
          >
            <UserIcon />
            <span>
              Patients ({dataMode === "live" ? livePatients.length : DEMO_PATIENTS.length})
            </span>
          </button>
        </div>

        {dataMode === "live" && (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void loadLiveDashboard()}
          >
            Refresh
          </button>
        )}
      </div>

      {loading && (
        <div className="surface state-card" role="status" aria-live="polite">
          <h2>Loading clinic records...</h2>
          <p className="muted-text">Syncing appointments and patient directory.</p>
        </div>
      )}

      {!loading && errorMsg && (
        <div className="surface state-card state-error" role="alert">
          <h2>Unable to load live clinic data</h2>
          <p className="muted-text">{errorMsg}</p>
          <div className="hero-actions">
            <button
              type="button"
              className="btn-primary"
              onClick={() => void loadLiveDashboard()}
            >
              Retry
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setDataMode("demo")}
            >
              Switch to Demo Preview
            </button>
          </div>
        </div>
      )}

      {!loading && !errorMsg && dataMode === "live" && activeTab === "appointments" && (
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

            {filteredLiveAppointments.length === 0 ? (
              <p className="muted-text">No appointments match this filter.</p>
            ) : (
              <ul className="schedule-list" aria-label="Appointments list">
                {filteredLiveAppointments.map((appt) => {
                  const pt = patientLookup.get(appt.patientId);
                  return (
                    <li key={appt.id}>
                      <button
                        type="button"
                        className={`schedule-row ${
                          selectedLiveAppt?.id === appt.id ? "selected" : ""
                        }`}
                        onClick={() => setSelectedLiveAppt(appt)}
                      >
                        <div className="schedule-time tabular">
                          <strong>
                            {formatUtcRange(appt.startsAt, appt.endsAt, activeTimezone)}
                          </strong>
                          <span className="muted-text">Source: {appt.bookingSource}</span>
                        </div>
                        <div className="schedule-patient">
                          <strong>{pt?.fullName ?? appt.patientId}</strong>
                          <span className="muted-text">
                            {appt.reasonSummary ?? "Clinic visit"}
                          </span>
                        </div>
                        <div className="schedule-meta">
                          <StatusBadge status={appt.status} />
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <aside className="surface detail-panel" aria-label="Appointment detail">
            {selectedLiveAppt ? (
              <>
                <div className="detail-top">
                  <div>
                    <h2>
                      {patientLookup.get(selectedLiveAppt.patientId)?.fullName ??
                        selectedLiveAppt.patientId}
                    </h2>
                    <p className="muted-text tabular">
                      {patientLookup.get(selectedLiveAppt.patientId)?.phone ?? ""}
                    </p>
                  </div>
                  <StatusBadge status={selectedLiveAppt.status} />
                </div>

                <dl className="profile-details">
                  <div>
                    <dt>Time Slot</dt>
                    <dd className="tabular">
                      {formatUtcRange(
                        selectedLiveAppt.startsAt,
                        selectedLiveAppt.endsAt,
                        activeTimezone,
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Channel</dt>
                    <dd className="capitalize">{selectedLiveAppt.bookingSource}</dd>
                  </div>
                  <div>
                    <dt>Visit Note</dt>
                    <dd>{selectedLiveAppt.reasonSummary ?? "None"}</dd>
                  </div>
                </dl>

                <div className="hero-actions">
                  {selectedLiveAppt.status === "requested" && (
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={actionBusy}
                      onClick={() =>
                        void handleStatusUpdate(selectedLiveAppt.id, "confirmed")
                      }
                    >
                      Confirm appointment
                    </button>
                  )}
                  {(selectedLiveAppt.status === "requested" ||
                    selectedLiveAppt.status === "confirmed") && (
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={actionBusy}
                      onClick={() =>
                        void handleStatusUpdate(selectedLiveAppt.id, "cancelled")
                      }
                    >
                      Cancel appointment
                    </button>
                  )}
                </div>
              </>
            ) : (
              <p className="muted-text">Select an appointment to inspect details.</p>
            )}
          </aside>
        </div>
      )}

      {!loading && !errorMsg && dataMode === "live" && activeTab === "patients" && (
        <div className="workspace-split">
          <div className="surface">
            <h2>Patient Directory</h2>
            {livePatients.length === 0 ? (
              <p className="muted-text">No patient records found.</p>
            ) : (
              <ul className="patient-list">
                {livePatients.map((patient) => (
                  <li key={patient.id}>
                    <button
                      type="button"
                      className={`patient-item-btn ${
                        selectedLivePatient?.id === patient.id ? "selected" : ""
                      }`}
                      onClick={() => setSelectedLivePatient(patient)}
                    >
                      <strong>{patient.fullName}</strong>
                      <span className="muted-text tabular">{patient.phone}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="surface">
            {selectedLivePatient ? (
              <>
                <h2>Patient Profile</h2>
                <dl className="profile-details">
                  <div>
                    <dt>Full Name</dt>
                    <dd>{selectedLivePatient.fullName}</dd>
                  </div>
                  <div>
                    <dt>Phone</dt>
                    <dd className="tabular">{selectedLivePatient.phone}</dd>
                  </div>
                  <div>
                    <dt>Email</dt>
                    <dd>{selectedLivePatient.email ?? "Not provided"}</dd>
                  </div>
                </dl>
                <h3>Appointments</h3>
                <ul className="compact-list">
                  {liveAppointments
                    .filter((a) => a.patientId === selectedLivePatient.id)
                    .map((appt) => (
                      <li key={appt.id} className="compact-list-item">
                        <span className="tabular">
                          {formatUtcRange(appt.startsAt, appt.endsAt, activeTimezone)}
                        </span>
                        <StatusBadge status={appt.status} />
                      </li>
                    ))}
                </ul>
              </>
            ) : (
              <p className="muted-text">Select a patient to view profile.</p>
            )}
          </div>
        </div>
      )}

      {!loading && dataMode === "demo" && activeTab === "appointments" && (
        <div className="workspace-split">
          <div className="surface">
            <div className="section-header">
              <h2>Schedule (Synthetic Preview)</h2>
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

            <ul className="schedule-list" aria-label="Appointments list">
              {filteredDemoAppointments.map((appt) => (
                <li key={appt.id}>
                  <button
                    type="button"
                    className={`schedule-row ${
                      selectedDemoAppt.id === appt.id ? "selected" : ""
                    }`}
                    onClick={() => setSelectedDemoAppt(appt)}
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
          </div>

          <aside className="surface detail-panel" aria-label="Appointment detail">
            <div className="detail-top">
              <div>
                <h2>{selectedDemoAppt.patientName}</h2>
                <p className="muted-text tabular">{selectedDemoAppt.patientPhone}</p>
              </div>
              <StatusBadge status={selectedDemoAppt.status} />
            </div>

            <dl className="profile-details">
              <div>
                <dt>Date &amp; Time</dt>
                <dd className="tabular">
                  {selectedDemoAppt.dateLabel}, {selectedDemoAppt.timeRange}
                </dd>
              </div>
              <div>
                <dt>Channel</dt>
                <dd className="capitalize">{selectedDemoAppt.bookingSource}</dd>
              </div>
              <div>
                <dt>Visit Note</dt>
                <dd>{selectedDemoAppt.reasonSummary}</dd>
              </div>
            </dl>

            <div className="evidence-box">
              <h3>
                <PhoneIcon />
                <span>Linked Reception Evidence</span>
              </h3>
              <ul className="transcript-list">
                {selectedDemoAppt.receptionTranscript.map((line, idx) => (
                  <li key={idx}>{line}</li>
                ))}
              </ul>
            </div>
          </aside>
        </div>
      )}

      {!loading && dataMode === "demo" && activeTab === "patients" && (
        <div className="workspace-split">
          <div className="surface">
            <h2>Patient Directory (Synthetic Preview)</h2>
            <ul className="patient-list">
              {DEMO_PATIENTS.map((patient) => (
                <li key={patient.id}>
                  <button
                    type="button"
                    className={`patient-item-btn ${
                      selectedDemoPatient.id === patient.id ? "selected" : ""
                    }`}
                    onClick={() => setSelectedDemoPatient(patient)}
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
                <dd>{selectedDemoPatient.fullName}</dd>
              </div>
              <div>
                <dt>Phone</dt>
                <dd className="tabular">{selectedDemoPatient.phone}</dd>
              </div>
              <div>
                <dt>Email</dt>
                <dd>{selectedDemoPatient.email ?? "Not provided"}</dd>
              </div>
            </dl>
          </div>
        </div>
      )}
    </section>
  );
}
