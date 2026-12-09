"""Email (Resend) and dashboard notification service (NOTIFY-01)."""

import logging
from typing import Any, Literal, Protocol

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


def render_appointment_email(
    *,
    event: NotificationEventType,
    patient_name: str,
    clinic_name: str,
    doctor_name: str,
    slot_label: str,
) -> tuple[str, str]:
    """Return (subject, plain_text_body) for approved MVP email events."""
    if event == "appointment_confirmed":
        subject = f"Appointment Confirmed — {clinic_name}"
        body = (
            f"Hello {patient_name},\n\n"
            f"Your appointment with {doctor_name} at {clinic_name} is confirmed for {slot_label}.\n"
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
    ) -> EmailDeliveryResult:
        if not self._api_key or "<your-" in self._api_key:
            return EmailDeliveryResult(
                ok=False,
                error="RESEND_API_KEY is not configured",
            )
        try:
            import resend

            resend.api_key = self._api_key
            response = resend.Emails.send(
                {
                    "from": self._from_email,
                    "to": [to_email],
                    "subject": subject,
                    "text": text_body,
                },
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
    ) -> None:
        self._repo = repo
        self._email_sender = email_sender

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

        if not patient_email:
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
        )

        if not existing_email:
            row = self._repo.record_notification(
                clinic_id=clinic_id,
                appointment_id=appointment_id,
                channel="email",
                recipient=patient_email,
                status="pending",
                idempotency_key=email_key,
            )
            notification_id = row["id"]
        else:
            notification_id = existing_email["id"]

        delivery = self._email_sender.send(
            to_email=patient_email,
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
