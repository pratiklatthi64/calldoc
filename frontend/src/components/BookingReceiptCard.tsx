import { useState } from "react";
import { Link } from "react-router-dom";
import { CalendarIcon, ShieldCheckIcon } from "./Icons";
import { DEMO_CLINIC } from "../data/mockClinicData";

export interface BookingReceipt {
  appointment_id: string;
  patient_name: string;
  patient_phone?: string;
  patient_email?: string;
  reason_summary?: string;
  doctor_name?: string;
  doctor_specialty?: string;
  clinic_name?: string;
  clinic_phone?: string;
  date: string;
  slot_time: string;
  status: string;
  booking_source?: string;
  created_at?: string;
  google_calendar_url?: string;
}

function buildFallbackGoogleCalendarUrl(receipt: BookingReceipt): string {
  if (receipt.google_calendar_url) return receipt.google_calendar_url;
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: `Doctor Appointment — ${receipt.doctor_name ?? DEMO_CLINIC.doctorName}`,
    details: `Patient: ${receipt.patient_name} | Phone: ${receipt.patient_phone ?? ""} | Date: ${receipt.date} ${receipt.slot_time} | Ref: ${receipt.appointment_id}`,
    location: receipt.clinic_name ?? DEMO_CLINIC.name,
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

interface BookingReceiptCardProps {
  receipt: BookingReceipt;
  redirectingNotice?: boolean;
}

export function BookingReceiptCard({ receipt, redirectingNotice }: BookingReceiptCardProps) {
  const [copiedRef, setCopiedRef] = useState(false);

  const copyRef = async () => {
    try {
      await navigator.clipboard?.writeText(receipt.appointment_id);
      setCopiedRef(true);
      window.setTimeout(() => setCopiedRef(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <section
      className="receipt-voucher"
      aria-label="Appointment Booking Receipt"
    >
      <div className="receipt-voucher-head">
        <div>
          <span className="receipt-verified-chip">
            <ShieldCheckIcon />
            <span>Booking Receipt · {receipt.status.toUpperCase()}</span>
          </span>
          <h3 className="receipt-clinic-title">
            {receipt.clinic_name ?? DEMO_CLINIC.name}
          </h3>
          <p className="receipt-subtitle">
            {receipt.doctor_name ?? DEMO_CLINIC.doctorName} ·{" "}
            {receipt.doctor_specialty ?? DEMO_CLINIC.specialty}
          </p>
        </div>

        <div className="receipt-ref-box">
          <span className="receipt-field-label">Reference ID</span>
          <code className="receipt-ref-code">{receipt.appointment_id}</code>
        </div>
      </div>

      <div className="receipt-divider" aria-hidden="true" />

      <div className="receipt-grid">
        <div className="receipt-field">
          <span className="receipt-field-label">Patient Name</span>
          <strong className="receipt-field-value">{receipt.patient_name}</strong>
        </div>

        <div className="receipt-field">
          <span className="receipt-field-label">Phone Number</span>
          <strong className="receipt-field-value tabular">
            {receipt.patient_phone || "Provided on call"}
          </strong>
        </div>

        <div className="receipt-field">
          <span className="receipt-field-label">Email Sent To</span>
          <strong className="receipt-field-value">
            {receipt.patient_email || "Not provided"}
          </strong>
        </div>

        <div className="receipt-field">
          <span className="receipt-field-label">Appointment Date</span>
          <strong className="receipt-field-value tabular">{receipt.date}</strong>
        </div>

        <div className="receipt-field">
          <span className="receipt-field-label">Time Slot (IST)</span>
          <strong className="receipt-field-value tabular">{receipt.slot_time}</strong>
        </div>

        <div className="receipt-field">
          <span className="receipt-field-label">Visit Reason</span>
          <strong className="receipt-field-value">
            {receipt.reason_summary || "General Consultation"}
          </strong>
        </div>
      </div>

      <div className="receipt-actions">
        <a
          href={buildFallbackGoogleCalendarUrl(receipt)}
          target="_blank"
          rel="noopener noreferrer"
          className="btn-primary"
        >
          <CalendarIcon />
          <span>Add to Google Calendar</span>
        </a>
        <button type="button" className="btn-secondary" onClick={() => window.print?.()}>
          Print / Save Receipt
        </button>
        <button type="button" className="btn-secondary" onClick={copyRef}>
          {copiedRef ? "Ref Copied" : "Copy Ref ID"}
        </button>
        <Link className="btn-secondary" to="/dashboard">
          View on Dashboard
        </Link>
      </div>

      {redirectingNotice && (
        <p className="receipt-redirect-note">
          Call ended — redirecting you to your Dashboard...
        </p>
      )}
    </section>
  );
}
