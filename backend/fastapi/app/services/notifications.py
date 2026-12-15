"""Email (Resend) and dashboard notification service (NOTIFY-01)."""

import base64
import html
import logging
from datetime import datetime, timezone
from typing import Any, Literal, Protocol
from urllib.parse import urlencode

from pydantic import BaseModel

from app.config import Settings
from app.db.repositories import NotificationRepository

logger = logging.getLogger("calldoc.notifications")

NotificationEventType = Literal[
    "appointment_confirmed",
    "appointment_cancelled",
    "appointment_rescheduled",
]


class EmailDeliveryResult(BaseModel):
    ok: bool
    provider_message_id: str | None = None
    error: str | None = None


class NotificationOutcome(BaseModel):
    email_sent: bool
    email_status: str
    dashboard_recorded: bool
    provider_message_id: str | None = None
    error: str | None = None
    deduplicated: bool = False


class EmailSender(Protocol):
    """Protocol for transactional email providers (e.g., Resend)."""

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        idempotency_key: str,
    ) -> EmailDeliveryResult: ...


def build_google_calendar_url(
    *,
    title: str,
    starts_at_utc: datetime,
    ends_at_utc: datetime,
    details: str,
    location: str,
) -> str:
    """Build a one-click Add to Google Calendar template URL."""
    start_str = starts_at_utc.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    end_str = ends_at_utc.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    query = urlencode(
        {
            "action": "TEMPLATE",
            "text": title,
            "dates": f"{start_str}/{end_str}",
            "details": details,
            "location": location,
        }
    )
    return f"https://calendar.google.com/calendar/render?{query}"


def build_ics_invite(
    *,
    uid: str,
    title: str,
    starts_at_utc: datetime,
    ends_at_utc: datetime,
    description: str,
    location: str,
) -> bytes:
    """Build an RFC 5545 .ics calendar invite attachment."""
    fmt = "%Y%m%dT%H%M%SZ"
    now_str = datetime.now(timezone.utc).strftime(fmt)
    start_str = starts_at_utc.astimezone(timezone.utc).strftime(fmt)
    end_str = ends_at_utc.astimezone(timezone.utc).strftime(fmt)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CallDoc Clinic//EN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{now_str}",
        f"DTSTART:{start_str}",
        f"DTEND:{end_str}",
        f"SUMMARY:{title}",
        f"DESCRIPTION:{description.replace(chr(10), ' ')}",
        f"LOCATION:{location}",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines).encode("utf-8")


def render_appointment_email(
    *,
    event: NotificationEventType,
    patient_name: str,
    clinic_name: str,
    doctor_name: str,
    slot_label: str,
    starts_at_utc: datetime | None = None,
    ends_at_utc: datetime | None = None,
) -> tuple[str, str]:
    """Return (subject, plain_text_body) for approved MVP email events."""
    gcal_line = ""
    if event != "appointment_cancelled" and starts_at_utc and ends_at_utc:
        gcal_url = build_google_calendar_url(
            title=f"Doctor Appointment — {doctor_name}",
            starts_at_utc=starts_at_utc,
            ends_at_utc=ends_at_utc,
            details=f"Patient: {patient_name} | Clinic: {clinic_name}",
            location=clinic_name,
        )
        gcal_line = f"\nAdd to Google Calendar: {gcal_url}\n"

    if event == "appointment_confirmed":
        subject = f"Appointment Confirmed — {clinic_name}"
        body = (
            f"Hello {patient_name},\n\n"
            f"Your appointment with {doctor_name} at {clinic_name} is confirmed for {slot_label}.\n"
            f"{gcal_line}"
            "If you need to reschedule or cancel, please contact our clinic reception.\n"
        )
        return subject, body

    if event == "appointment_cancelled":
        subject = f"Appointment Cancelled — {clinic_name}"
        body = (
            f"Hello {patient_name},\n\n"
            f"Your appointment with {doctor_name} at {clinic_name} ({slot_label}) has been cancelled.\n"
            "Please contact our clinic reception if you would like to book another slot.\n"
        )
        return subject, body

    subject = f"Appointment Rescheduled — {clinic_name}"
    body = (
        f"Hello {patient_name},\n\n"
        f"Your appointment with {doctor_name} at {clinic_name} has been rescheduled to {slot_label}.\n"
        f"{gcal_line}"
        "If you have any scheduling questions, please contact our clinic reception.\n"
    )
    return subject, body


class ResendEmailSender:
    """Server-side Resend email adapter (never expose RESEND_API_KEY)."""

    def __init__(self, settings: Settings) -> None:
        self._api_key = settings.resend_api_key
        self._from_email = settings.resend_from_email

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        idempotency_key: str,
        html_body: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> EmailDeliveryResult:
        if not self._api_key or "<your-" in self._api_key:
            return EmailDeliveryResult(
                ok=False,
                error="RESEND_API_KEY is not configured",
            )
        try:
            import resend

            resend.api_key = self._api_key
            params: dict[str, Any] = {
                "from": self._from_email,
                "to": [to_email],
                "subject": subject,
                "text": text_body,
            }
            if html_body:
                params["html"] = html_body
            if attachments:
                params["attachments"] = attachments
            response = resend.Emails.send(
                params,
                options={"idempotency_key": idempotency_key},
            )
            message_id = (
                response.get("id")
                if isinstance(response, dict)
                else getattr(response, "id", None)
            )
            return EmailDeliveryResult(ok=True, provider_message_id=message_id)
        except Exception as exc:  # noqa: BLE001 - provider errors must stay isolated
            logger.warning("Resend delivery failed: %s", type(exc).__name__)
            return EmailDeliveryResult(
                ok=False,
                error=f"Email provider error ({type(exc).__name__})",
            )


class NotificationService:
    """Coordinates idempotent Resend emails and clinic dashboard notifications."""

    def __init__(
        self,
        repo: NotificationRepository,
        email_sender: EmailSender,
        *,
        default_recipient_email: str | None = None,
    ) -> None:
        self._repo = repo
        self._email_sender = email_sender
        self._default_recipient_email = (default_recipient_email or "").strip() or None

    def notify_appointment_event(
        self,
        *,
        clinic_id: str,
        appointment_id: str,
        event: NotificationEventType,
        patient_name: str,
        patient_email: str | None,
        clinic_name: str,
        doctor_name: str,
        slot_label: str,
        idempotency_key: str,
        starts_at_utc: datetime | None = None,
        ends_at_utc: datetime | None = None,
    ) -> NotificationOutcome:
        """Send email (if email provided) + record dashboard event safely."""
        dashboard_key = f"{idempotency_key}:dashboard"
        existing_dash = self._repo.get_by_idempotency_key(dashboard_key)
        dashboard_recorded = bool(existing_dash)
        if not existing_dash:
            self._repo.record_notification(
                clinic_id=clinic_id,
                appointment_id=appointment_id,
                channel="dashboard",
                recipient=clinic_id,
                status="sent",
                idempotency_key=dashboard_key,
            )
            dashboard_recorded = True

        target_email = (patient_email or "").strip() or self._default_recipient_email
        if not target_email:
            return NotificationOutcome(
                email_sent=False,
                email_status="skipped_no_email",
                dashboard_recorded=dashboard_recorded,
            )

        email_key = f"{idempotency_key}:email"
        existing_email = self._repo.get_by_idempotency_key(email_key)
        if existing_email and existing_email.get("status") == "sent":
            return NotificationOutcome(
                email_sent=True,
                email_status="sent",
                dashboard_recorded=dashboard_recorded,
                provider_message_id=existing_email.get("provider_message_id"),
                deduplicated=True,
            )

        subject, body = render_appointment_email(
            event=event,
            patient_name=patient_name,
            clinic_name=clinic_name,
            doctor_name=doctor_name,
            slot_label=slot_label,
            starts_at_utc=starts_at_utc,
            ends_at_utc=ends_at_utc,
        )

        html_body: str | None = None
        attachments: list[dict[str, Any]] | None = None
        if event != "appointment_cancelled" and starts_at_utc and ends_at_utc:
            gcal_url = build_google_calendar_url(
                title=f"Doctor Appointment — {doctor_name}",
                starts_at_utc=starts_at_utc,
                ends_at_utc=ends_at_utc,
                details=f"Patient: {patient_name} | Clinic: {clinic_name}",
                location=clinic_name,
            )
            html_body = (
                f"<p>Hello {html.escape(patient_name)},</p>"
                f"<p>Your appointment with <strong>{html.escape(doctor_name)}</strong> at "
                f"<strong>{html.escape(clinic_name)}</strong> is confirmed for "
                f"<strong>{html.escape(slot_label)}</strong>.</p>"
                f'<p><a href="{html.escape(gcal_url)}" style="display:inline-block;padding:10px 16px;'
                'background:#0f5c4e;color:#ffffff;text-decoration:none;border-radius:8px;font-weight:600;">'
                "Add to Google Calendar</a></p>"
            )
            ics_bytes = build_ics_invite(
                uid=f"{appointment_id}@calldoc",
                title=f"Doctor Appointment — {doctor_name}",
                starts_at_utc=starts_at_utc,
                ends_at_utc=ends_at_utc,
                description=f"Appointment with {doctor_name} at {clinic_name}",
                location=clinic_name,
            )
            attachments = [
                {
                    "filename": "appointment.ics",
                    "content": base64.b64encode(ics_bytes).decode("ascii"),
                    "content_type": "text/calendar",
                }
            ]

        if not existing_email:
            row = self._repo.record_notification(
                clinic_id=clinic_id,
                appointment_id=appointment_id,
                channel="email",
                recipient=target_email,
                status="pending",
                idempotency_key=email_key,
            )
            notification_id = row["id"]
        else:
            notification_id = existing_email["id"]

        try:
            delivery = self._email_sender.send(  # type: ignore[call-arg]
                to_email=target_email,
                subject=subject,
                text_body=body,
                idempotency_key=email_key,
                html_body=html_body,
                attachments=attachments,
            )
        except TypeError:
            delivery = self._email_sender.send(
                to_email=target_email,
                subject=subject,
                text_body=body,
                idempotency_key=email_key,
            )

        if delivery.ok:
            self._repo.update_status(
                notification_id,
                status="sent",
                provider_message_id=delivery.provider_message_id,
            )
            return NotificationOutcome(
                email_sent=True,
                email_status="sent",
                dashboard_recorded=dashboard_recorded,
                provider_message_id=delivery.provider_message_id,
            )

        self._repo.update_status(notification_id, status="failed")
        return NotificationOutcome(
            email_sent=False,
            email_status="failed",
            dashboard_recorded=dashboard_recorded,
            error=delivery.error,
        )
