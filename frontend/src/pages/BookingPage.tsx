import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ApiClientError,
  createAppointment,
  fetchAvailability,
  fetchClinicContext,
  type ApiAppointment,
  type ClinicContext,
  type SlotWindow,
} from "../api/calldocApi";
import { CalendarIcon, ShieldCheckIcon } from "../components/Icons";
import { DEMO_CLINIC } from "../data/mockClinicData";

function formatLocalSlot(iso: string, timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-IN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
      timeZone,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export function BookingPage() {
  const [clinic, setClinic] = useState<ClinicContext | null>(null);
  const [selectedDate, setSelectedDate] = useState("2026-12-10");
  const [slots, setSlots] = useState<SlotWindow[]>([]);
  const [selectedSlot, setSelectedSlot] = useState<SlotWindow | null>(null);

  const [slotsLoading, setSlotsLoading] = useState(true);
  const [slotsError, setSlotsError] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [reasonSummary, setReasonSummary] = useState("");
  const [confirmedCheck, setConfirmedCheck] = useState(false);

  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID());
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [bookedAppt, setBookedAppt] = useState<ApiAppointment | null>(null);

  const loadAvailability = useCallback(async (dateValue: string) => {
    setSlotsLoading(true);
    setSlotsError(null);
    setSelectedSlot(null);
    try {
      const ctx = clinic ?? (await fetchClinicContext());
      if (!clinic) {
        setClinic(ctx);
      }
      const avail = await fetchAvailability(ctx.doctorId, dateValue);
      setSlots(avail.slots);
      if (avail.slots.length > 0) {
        setSelectedSlot(avail.slots[0]);
      }
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Unable to reach FastAPI availability service.";
      setSlotsError(message);
      setSlots([]);
    } finally {
      setSlotsLoading(false);
    }
  }, [clinic]);

  useEffect(() => {
    void loadAvailability(selectedDate);
  }, [selectedDate, loadAvailability]);

  const resetIdempotencyKey = () => {
    setIdempotencyKey(crypto.randomUUID());
    setBookedAppt(null);
    setSubmitError(null);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!clinic || !selectedSlot || !confirmedCheck) {
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await createAppointment(
        {
          doctorId: clinic.doctorId,
          patient: {
            fullName: fullName.trim(),
            phone: phone.trim(),
            email: email.trim() || undefined,
          },
          startsAt: selectedSlot.startsAt,
          endsAt: selectedSlot.endsAt,
          bookingSource: "web",
          reasonSummary: reasonSummary.trim() || undefined,
        },
        idempotencyKey,
      );
      setBookedAppt(created);
      void loadAvailability(selectedDate);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setSubmitError(`${err.code}: ${err.message}`);
      } else {
        setSubmitError("Booking request failed. You can safely retry with the same confirmation.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const clinicName = clinic?.clinicName ?? DEMO_CLINIC.name;
  const doctorName = clinic?.doctorName ?? DEMO_CLINIC.doctorName;
  const specialty = clinic?.specialty ?? DEMO_CLINIC.specialty;
  const tz = clinic?.timezone ?? DEMO_CLINIC.timezone;

  return (
    <section className="dashboard-container">
      <div className="workspace-header">
        <div>
          <h1>Book an Appointment</h1>
          <p className="muted-text">
            {clinicName} · {doctorName} ({specialty})
          </p>
        </div>
        <div className="demo-pill" role="note">
          {clinic ? "Live FastAPI Booking" : "Connecting to FastAPI..."}
        </div>
      </div>

      {bookedAppt && (
        <div className="surface confirmation-banner" role="status">
          <h2>Appointment Confirmed</h2>
          <p>
            Booking ID: <strong className="tabular">{bookedAppt.id}</strong> ·{" "}
            Status: <strong>{bookedAppt.status}</strong> ·{" "}
            Time: <strong className="tabular">{formatLocalSlot(bookedAppt.startsAt, tz)}</strong>
          </p>
        </div>
      )}

      <div className="workspace-split">
        <div className="surface">
          <h2>1. Choose Date &amp; Time</h2>
          <div className="form-field">
            <label htmlFor="booking-date">Preferred date</label>
            <input
              id="booking-date"
              type="date"
              value={selectedDate}
              onChange={(e) => {
                setSelectedDate(e.target.value);
                resetIdempotencyKey();
              }}
            />
          </div>

          <p className="field-label">Available slots ({tz})</p>

          {slotsLoading && (
            <p className="muted-text" role="status">
              Loading available slots...
            </p>
          )}

          {slotsError && (
            <div className="error-inline" role="alert">
              <p>{slotsError}</p>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void loadAvailability(selectedDate)}
              >
                Retry
              </button>
            </div>
          )}

          {!slotsLoading && !slotsError && slots.length === 0 && (
            <p className="muted-text">
              No open slots are available on {selectedDate}. Please choose another day.
            </p>
          )}

          {!slotsLoading && !slotsError && slots.length > 0 && (
            <div className="slot-grid" role="radiogroup" aria-label="Available time slots">
              {slots.map((slot) => {
                const isSelected = selectedSlot?.startsAt === slot.startsAt;
                return (
                  <button
                    key={slot.startsAt}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    className={`slot-pill tabular ${isSelected ? "selected" : ""}`}
                    onClick={() => {
                      setSelectedSlot(slot);
                      resetIdempotencyKey();
                    }}
                  >
                    <CalendarIcon />
                    <span>{formatLocalSlot(slot.startsAt, tz)}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="surface">
          <h2>2. Patient Details</h2>
          <form className="booking-form" onSubmit={handleSubmit}>
            <div className="form-field">
              <label htmlFor="patient-name">Full name</label>
              <input
                id="patient-name"
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => {
                  setFullName(e.target.value);
                  resetIdempotencyKey();
                }}
                placeholder="e.g. Asha Sharma"
              />
            </div>
            <div className="form-field">
              <label htmlFor="patient-phone">Phone number</label>
              <input
                id="patient-phone"
                type="tel"
                required
                minLength={7}
                value={phone}
                onChange={(e) => {
                  setPhone(e.target.value);
                  resetIdempotencyKey();
                }}
                placeholder="+91 98765 43210"
              />
            </div>
            <div className="form-field">
              <label htmlFor="patient-email">Email (optional, for confirmation)</label>
              <input
                id="patient-email"
                type="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  resetIdempotencyKey();
                }}
                placeholder="asha@example.com"
              />
            </div>
            <div className="form-field">
              <label htmlFor="visit-reason">Brief visit reason (optional)</label>
              <input
                id="visit-reason"
                type="text"
                value={reasonSummary}
                onChange={(e) => {
                  setReasonSummary(e.target.value);
                  resetIdempotencyKey();
                }}
                placeholder="Routine checkup or follow-up"
              />
            </div>

            <div className="summary-strip">
              <ShieldCheckIcon />
              <span>
                {selectedSlot ? (
                  <>
                    Selected:{" "}
                    <strong className="tabular">
                      {selectedDate} at {formatLocalSlot(selectedSlot.startsAt, tz)}
                    </strong>
                  </>
                ) : (
                  "Select an available time slot to continue"
                )}
              </span>
            </div>

            <label className="confirm-checkbox">
              <input
                type="checkbox"
                checked={confirmedCheck}
                onChange={(e) => setConfirmedCheck(e.target.checked)}
              />
              <span>I confirm these appointment details are accurate.</span>
            </label>

            {submitError && (
              <div className="error-inline" role="alert">
                <p>{submitError}</p>
              </div>
            )}

            <button
              type="submit"
              className="btn-primary"
              disabled={submitting || !clinic || !selectedSlot || !confirmedCheck}
            >
              {submitting ? "Booking..." : "Confirm booking"}
            </button>
          </form>
        </div>
      </div>
    </section>
  );
}
