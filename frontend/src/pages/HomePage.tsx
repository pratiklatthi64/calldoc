import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ActivityIcon,
  ArrowRightIcon,
  CalendarIcon,
  ChevronDownIcon,
  ClockIcon,
  LockIcon,
  MailIcon,
  MicIcon,
  PhoneIcon,
  ShieldCheckIcon,
} from "../components/Icons";
import { DEMO_CLINIC } from "../data/mockClinicData";

interface PreviewSlot {
  time: string;
  patientOrLabel: string;
  channel: string;
  statusClass: "confirmed" | "requested" | "open" | "break";
  badgeText: string;
}

const PREVIEW_DAYS: Record<"thu" | "fri", { label: string; rows: PreviewSlot[] }> = {
  thu: {
    label: "Thu, 10 Dec",
    rows: [
      {
        time: "09:00 AM",
        patientOrLabel: "Open 15-min consultation slot",
        channel: "C++ verified open window",
        statusClass: "open",
        badgeText: "Book",
      },
      {
        time: "10:00 AM",
        patientOrLabel: "Asha Sharma · Routine checkup",
        channel: "Voice AI · Sarvam + LangGraph",
        statusClass: "confirmed",
        badgeText: "Confirmed",
      },
      {
        time: "10:30 AM",
        patientOrLabel: "Rohan Kulkarni · Follow-up",
        channel: "Web self-booking",
        statusClass: "requested",
        badgeText: "Requested",
      },
      {
        time: "01:00 PM",
        patientOrLabel: "Clinic Lunch Break",
        channel: "Blocked in doctor schedule",
        statusClass: "break",
        badgeText: "Break",
      },
      {
        time: "02:30 PM",
        patientOrLabel: "Open afternoon slot",
        channel: "Instant confirmation ready",
        statusClass: "open",
        badgeText: "Book",
      },
    ],
  },
  fri: {
    label: "Fri, 11 Dec",
    rows: [
      {
        time: "09:30 AM",
        patientOrLabel: "Meenakshi Iyer · General consult",
        channel: "Voice AI · Confirmed by caller",
        statusClass: "confirmed",
        badgeText: "Confirmed",
      },
      {
        time: "10:15 AM",
        patientOrLabel: "Open morning slot",
        channel: "C++ verified open window",
        statusClass: "open",
        badgeText: "Book",
      },
      {
        time: "11:00 AM",
        patientOrLabel: "Open morning slot",
        channel: "C++ verified open window",
        statusClass: "open",
        badgeText: "Book",
      },
      {
        time: "01:00 PM",
        patientOrLabel: "Clinic Lunch Break",
        channel: "Blocked in doctor schedule",
        statusClass: "break",
        badgeText: "Break",
      },
      {
        time: "03:00 PM",
        patientOrLabel: "Open afternoon slot",
        channel: "Instant confirmation ready",
        statusClass: "open",
        badgeText: "Book",
      },
    ],
  },
};

const FAQS = [
  {
    q: "Does the AI give medical advice or diagnose patients?",
    a: "No. Safety pre-checks run before the LLM on every turn. Clinical symptoms, prescription questions, and emergencies never get medical answers — they immediately trigger calm escalation to clinic staff.",
  },
  {
    q: "How does CallDoc prevent double-booking across voice and web?",
    a: "Every appointment check and write passes through a deterministic C++17 scheduling engine (`calldoc_cpp`) backed by PostgreSQL GiST exclusion constraints and idempotency keys.",
  },
  {
    q: "Which voice languages and audio formats are supported?",
    a: "Sarvam AI handles Indian English and Indic speech (`saaras:v4` STT + `bulbul:v4-flash` 8 kHz telephony TTS), streaming over `/ws/exotel` or directly in your browser at `/call`.",
  },
  {
    q: "How do I see voice bookings and manage clinic schedules?",
    a: "Every booking from voice calls or web forms lands in Supabase and appears in the Clinic Dashboard (`/dashboard`), where staff can confirm, reschedule, or cancel with full audit tracking.",
  },
];

export function HomePage() {
  const [previewDay, setPreviewDay] = useState<"thu" | "fri">("thu");
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const currentPreview = PREVIEW_DAYS[previewDay];

  return (
    <div className="landing-stack">
      {/* 1. Split Hero + Interactive Clinic Browser Window */}
      <section className="landing-hero">
        <div>
          <h1>Clinic reception that answers every call and keeps your schedule clear.</h1>
          <p className="hero-lead">
            CallDoc pairs natural Sarvam voice reception with a deterministic C++
            scheduling engine — verifying doctor availability, pausing for explicit
            confirmation, and locking appointments with zero double-booking.
          </p>

          <div className="hero-actions">
            <Link className="btn-primary" to="/call">
              <MicIcon />
              <span>Talk to AI Receptionist</span>
            </Link>
            <Link className="btn-secondary" to="/book">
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
              <span>Strict clinical guardrails — medical questions escalate to staff</span>
            </li>
            <li>
              <LockIcon />
              <span>C++ conflict detection + PostgreSQL GiST slot locking</span>
            </li>
            <li>
              <PhoneIcon />
              <span>
                {DEMO_CLINIC.name} · {DEMO_CLINIC.phone} ({DEMO_CLINIC.timezone})
              </span>
            </li>
          </ul>
        </div>

        <aside className="product-window" aria-label="Interactive schedule preview">
          <div className="window-bar">
            <div className="window-dots" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
            <span className="window-url">calldoc.clinic/schedule</span>
            <span className="window-pill">
              <span className="live-dot" aria-hidden="true" />
              C++ Verified
            </span>
          </div>

          <div className="window-body">
            <div className="window-toolbar">
              <div>
                <strong>{DEMO_CLINIC.doctorName}</strong>
                <span>
                  {DEMO_CLINIC.specialty} · 15-min slots
                </span>
              </div>

              <div className="day-switcher" role="group" aria-label="Preview day switcher">
                <button
                  type="button"
                  className={previewDay === "thu" ? "active" : ""}
                  onClick={() => setPreviewDay("thu")}
                >
                  Thu 10 Dec
                </button>
                <button
                  type="button"
                  className={previewDay === "fri" ? "active" : ""}
                  onClick={() => setPreviewDay("fri")}
                >
                  Fri 11 Dec
                </button>
              </div>
            </div>

            <div className="preview-slot-list">
              {currentPreview.rows.map((row) => (
                <div
                  key={`${previewDay}-${row.time}`}
                  className={`preview-slot-row ${
                    row.statusClass === "open"
                      ? "is-open"
                      : row.statusClass === "break"
                        ? "is-break"
                        : ""
                  }`}
                >
                  <span className="preview-time tabular">{row.time}</span>
                  <div className="preview-meta">
                    <strong>{row.patientOrLabel}</strong>
                    <small>{row.channel}</small>
                  </div>
                  {row.statusClass === "open" ? (
                    <Link className="preview-action" to="/book">
                      {row.badgeText} →
                    </Link>
                  ) : row.statusClass === "break" ? (
                    <span className="source-chip">{row.badgeText}</span>
                  ) : (
                    <span className={`status-badge status-${row.statusClass}`}>
                      {row.badgeText}
                    </span>
                  )}
                </div>
              ))}
            </div>

            <div className="preview-footer-note">
              <span>Synthetic preview schedule ({currentPreview.label})</span>
              <Link className="preview-action" to="/dashboard">
                View live appointments →
              </Link>
            </div>
          </div>
        </aside>
      </section>

      {/* 2. Quick Entry Actions (Practo / Cliniko style) */}
      <section aria-label="Primary clinic workflows">
        <div className="section-heading">
          <h2>Three live workflows, one unified clinic backend.</h2>
          <p>
            Start a voice conversation, reserve an open consultation slot, or manage
            doctor schedules from a single front-desk console.
          </p>
        </div>

        <div className="quick-actions-grid">
          <Link className="action-tile" to="/call">
            <div>
              <div className="action-icon-box">
                <MicIcon />
              </div>
              <h3 style={{ marginTop: "0.85rem" }}>Live AI Voice Reception</h3>
              <p>
                Speak with your microphone over real 8 kHz PCM streams powered by
                Sarvam STT/TTS and LangGraph confirmation.
              </p>
            </div>
            <span className="action-tile-link">
              Open Voice Studio <ArrowRightIcon />
            </span>
          </Link>

          <Link className="action-tile" to="/book">
            <div>
              <div className="action-icon-box">
                <CalendarIcon />
              </div>
              <h3 style={{ marginTop: "0.85rem" }}>Online Slot Booking</h3>
              <p>
                Query real-time clinic windows calculated by C++, pick a time slot, and
                submit idempotent web bookings.
              </p>
            </div>
            <span className="action-tile-link">
              Book a Time Slot <ArrowRightIcon />
            </span>
          </Link>

          <Link className="action-tile" to="/dashboard">
            <div>
              <div className="action-icon-box">
                <ActivityIcon />
              </div>
              <h3 style={{ marginTop: "0.85rem" }}>Doctor &amp; Staff Dashboard</h3>
              <p>
                Review incoming Voice AI and Web appointments, filter by status, and
                confirm or cancel visits with audit history.
              </p>
            </div>
            <span className="action-tile-link">
              Open Schedule Console <ArrowRightIcon />
            </span>
          </Link>
        </div>
      </section>

      {/* 3. Five-Step Connected Pipeline (Trueatoms flow) */}
      <section className="pipeline-band" aria-label="How CallDoc processes every call">
        <div className="section-heading" style={{ marginBottom: 0 }}>
          <h2>One patient request. Five connected stages.</h2>
          <p>
            Conversational speech stays decoupled from clinical rules and database
            consistency at every step.
          </p>
        </div>

        <div className="pipeline-steps">
          <div className="pipeline-node">
            <div className="pipeline-node-icon">
              <PhoneIcon />
            </div>
            <strong>1. Inbound Voice / Mic</strong>
            <p>8 kHz PCM audio arrives over WebSocket with pause-based turn detection.</p>
          </div>

    <div className="pipeline-node">
            <div className="pipeline-node-icon">
              <MicIcon />
            </div>
            <strong>2. Sarvam Speech AI</strong>
            <p>Saaras v4 transcribes Indian English &amp; Indic speech cleanly.</p>
          </div>

          <div className="pipeline-node">
            <div className="pipeline-node-icon">
              <ShieldCheckIcon />
            </div>
            <strong>3. Safety &amp; LangGraph</strong>
            <p>Guardrails block clinical/unsafe asks and pause cleanly for Yes/No.</p>
          </div>

          <div className="pipeline-node">
            <div className="pipeline-node-icon">
              <ClockIcon />
            </div>
            <strong>4. C++ Slot Engine</strong>
            <p>Deterministic interval arithmetic verifies working hours and overlaps.</p>
          </div>

          <div className="pipeline-node">
            <div className="pipeline-node-icon">
              <MailIcon />
            </div>
            <strong>5. Supabase + Email</strong>
            <p>PostgreSQL GiST lock commits the visit and triggers notification logs.</p>
          </div>
        </div>
      </section>

      {/* 4. Bento Capability Grid (Trueatoms 3x2 micro-UI tiles) */}
      <section aria-label="Core scheduling and safety features">
        <div className="section-heading">
          <h2>Built for real clinic constraints, not generic chatbots.</h2>
          <p>
            Every boundary between AI reasoning, scheduling math, and patient records is
            explicitly enforced.
          </p>
        </div>

        <div className="bento-grid">
          <article className="bento-card">
            <div>
              <h3>Smart Slot Availability</h3>
              <p>
                Doctor working windows and lunch breaks resolve accurately in clinic-local
                timezones (Asia/Kolkata).
              </p>
            </div>
            <div className="micro-preview">
              <div className="micro-chips">
                <span className="micro-chip">09:00 AM</span>
                <span className="micro-chip is-active">10:00 AM</span>
                <span className="micro-chip">10:30 AM</span>
                <span className="micro-chip">02:15 PM</span>
              </div>
            </div>
          </article>

          <article className="bento-card">
            <div>
              <h3>Zero Double-Booking Lock</h3>
              <p>
                Concurrent callers and web patients cannot claim the same doctor interval,
                returning clean conflict alternatives.
              </p>
            </div>
            <div className="micro-preview">
              <strong>Conflict guard:</strong> 409 SLOT_CONFLICT rejected before write
            </div>
          </article>

          <article className="bento-card">
            <div>
              <h3>Clinical Safety Escalation</h3>
              <p>
                Symptoms, dosage asks, or emergencies bypass booking tools immediately and
                escalate to clinic staff.
              </p>
            </div>
            <div className="micro-preview">
              <span className="status-badge status-cancelled">Escalate to staff</span>{" "}
              <span className="muted-text">Zero medical advice generated</span>
            </div>
          </article>

          <article className="bento-card">
            <div>
              <h3>Explicit Confirm Pause</h3>
              <p>
                LangGraph checkpoints pause on every book, reschedule, or cancel until the
                patient replies clearly.
              </p>
            </div>
            <div className="micro-preview">
              &ldquo;Confirm Dr. Meera Nair at 10:00 AM?&rdquo; → <strong>Yes / No</strong>
            </div>
          </article>

          <article className="bento-card">
            <div>
              <h3>Unified Channel Tracking</h3>
              <p>
                Staff see immediately whether an appointment originated from an AI call or
                online web booking.
              </p>
            </div>
            <div className="micro-preview">
              <span className="source-chip source-voice">voice</span>{" "}
              <span className="source-chip">web</span>{" "}
              <span className="muted-text">Synced live</span>
            </div>
          </article>

          <article className="bento-card">
            <div>
              <h3>Idempotent Retries</h3>
              <p>
                Network blips or double-taps reuse Idempotency-Key headers instead of
                creating duplicate records.
              </p>
            </div>
            <div className="micro-preview">
              <strong>Retry-safe:</strong> Safe replay with zero duplicate rows
            </div>
          </article>
        </div>
      </section>

      {/* 5. Deep Forest Emerald Architectural Band */}
      <section className="emerald-band" aria-label="Deterministic architecture guarantee">
        <div>
          <h2>AI understands intent. Code enforces every clinic rule.</h2>
          <p>
            By separating natural speech understanding from deterministic C++17 interval
            checks and Supabase row locks, CallDoc keeps clinic calendars predictable under
            load.
          </p>
          <div className="hero-actions" style={{ marginTop: 0 }}>
            <Link className="btn-primary btn-on-dark" to="/call">
              <MicIcon />
              <span>Test Voice Reception</span>
            </Link>
          </div>
        </div>

        <div className="emerald-cards">
          <div className="emerald-card">
            <strong>Sarvam Saaras v4 + Bulbul v4</strong>
            <span>8 kHz telephony PCM output tuned for clear Indian English calls.</span>
          </div>
          <div className="emerald-card">
            <strong>C++17 + pybind11 Core</strong>
            <span>Fast slot math, break exclusion, and lifecycle transition guards.</span>
          </div>
          <div className="emerald-card">
            <strong>Supabase + pgvector + GiST</strong>
            <span>Clinic-scoped RLS policies and exclusion constraints in Postgres.</span>
          </div>
          <div className="emerald-card">
            <strong>FastAPI + Resend Alerts</strong>
            <span>Audit logs and confirmation dispatch decoupled cleanly via REST.</span>
          </div>
        </div>
      </section>

      {/* 6. Interactive FAQ Accordion */}
      <section className="faq-section" aria-label="Frequently asked questions">
        <div className="section-heading" style={{ marginBottom: 0 }}>
          <h2>A few clear answers.</h2>
          <p>
            Everything about safety guardrails, scheduling determinism, and live clinic
            testing in CallDoc.
          </p>
        </div>

        <div className="faq-list">
          {FAQS.map((item, idx) => {
            const isOpen = openFaq === idx;
            return (
              <div key={item.q} className="faq-item">
                <button
                  type="button"
                  className="faq-trigger"
                  aria-expanded={isOpen}
                  onClick={() => setOpenFaq(isOpen ? null : idx)}
                >
                  <span>{item.q}</span>
                  <ChevronDownIcon />
                </button>
                {isOpen && <p className="faq-answer">{item.a}</p>}
              </div>
            );
          })}
        </div>
      </section>

      {/* 7. Closing Callout */}
      <section className="closing-cta" aria-label="Get started with CallDoc">
        <h2>Ready to test CallDoc live?</h2>
        <p>
          Speak directly to the AI receptionist in your browser or book an appointment to
          watch it sync immediately to the clinic dashboard.
        </p>
        <div className="closing-cta-actions">
          <Link className="btn-primary btn-on-dark" to="/call">
            <MicIcon />
            <span>Start Voice Call</span>
          </Link>
          <Link className="btn-secondary btn-ghost-dark" to="/dashboard">
            <span>View Doctor Dashboard</span>
          </Link>
        </div>
      </section>
    </div>
  );
}
