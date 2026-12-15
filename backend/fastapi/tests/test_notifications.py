"""Tests for NOTIFY-01 Resend email & dashboard notification service."""

from types import SimpleNamespace
from typing import Any

from app.config import Settings
from app.db.repositories import NotificationRepository
from app.services.notifications import (
    EmailDeliveryResult,
    NotificationService,
    ResendEmailSender,
    render_appointment_email,
)


class _InMemoryNotificationTable:
    def __init__(self, store: list[dict[str, Any]]) -> None:
        self._store = store
        self._filters: list[tuple[str, Any]] = []
        self._limit: int | None = None
        self._op: str = "select"
        self._payload: dict[str, Any] = {}

    def select(self, *_args: Any) -> "_InMemoryNotificationTable":
        self._op = "select"
        return self

    def insert(self, payload: dict[str, Any]) -> "_InMemoryNotificationTable":
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> "_InMemoryNotificationTable":
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col: str, val: Any) -> "_InMemoryNotificationTable":
        self._filters.append((col, val))
        return self

    def limit(self, n: int) -> "_InMemoryNotificationTable":
        self._limit = n
        return self

    def execute(self) -> SimpleNamespace:
        if self._op == "insert":
            row = {"id": f"notif-{len(self._store) + 1}", **self._payload}
            self._store.append(row)
            return SimpleNamespace(data=[row])

        matched = [
            r
            for r in self._store
            if all(r.get(col) == val for col, val in self._filters)
        ]
        if self._op == "update":
            for r in matched:
                r.update(self._payload)
            return SimpleNamespace(data=matched)

        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class _FakeSupabaseForNotifications:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def table(self, _name: str) -> _InMemoryNotificationTable:
        return _InMemoryNotificationTable(self.rows)


class _FakeEmailSender:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.sent_calls: list[dict[str, str]] = []

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        idempotency_key: str,
    ) -> EmailDeliveryResult:
        self.sent_calls.append(
            {
                "to": to_email,
                "subject": subject,
                "body": text_body,
                "key": idempotency_key,
            }
        )
        if self.should_fail:
            return EmailDeliveryResult(ok=False, error="Simulated Resend outage")
        return EmailDeliveryResult(ok=True, provider_message_id="re_msg_123")


def test_email_templates_cover_all_mvp_events() -> None:
    for event, word in (
        ("appointment_confirmed", "confirmed"),
        ("appointment_cancelled", "cancelled"),
        ("appointment_rescheduled", "rescheduled"),
    ):
        subject, body = render_appointment_email(
            event=event,  # type: ignore[arg-type]
            patient_name="Asha Sharma",
            clinic_name="CallDoc Demo Clinic",
            doctor_name="Dr. Meera Nair",
            slot_label="2026-12-10 10:00 AM",
        )
        assert word in subject.lower()
        assert "Asha Sharma" in body


def test_notify_sends_email_records_dashboard_and_deduplicates_retries() -> None:
    fake_db = _FakeSupabaseForNotifications()
    repo = NotificationRepository(fake_db)  # type: ignore[arg-type]
    sender = _FakeEmailSender()
    service = NotificationService(repo=repo, email_sender=sender)

    first = service.notify_appointment_event(
        clinic_id="clinic-1",
        appointment_id="appt-1",
        event="appointment_confirmed",
        patient_name="Asha Sharma",
        patient_email="asha@example.com",
        clinic_name="CallDoc Demo Clinic",
        doctor_name="Dr. Meera Nair",
        slot_label="2026-12-10 10:00 AM",
        idempotency_key="booking-appt-1",
    )
    assert first.email_sent is True
    assert first.dashboard_recorded is True
    assert first.provider_message_id == "re_msg_123"
    assert first.deduplicated is False
    assert len(sender.sent_calls) == 1

    # Retry with the same idempotency_key must NOT send a duplicate email
    retry = service.notify_appointment_event(
        clinic_id="clinic-1",
        appointment_id="appt-1",
        event="appointment_confirmed",
        patient_name="Asha Sharma",
        patient_email="asha@example.com",
        clinic_name="CallDoc Demo Clinic",
        doctor_name="Dr. Meera Nair",
        slot_label="2026-12-10 10:00 AM",
        idempotency_key="booking-appt-1",
    )
    assert retry.deduplicated is True
    assert len(sender.sent_calls) == 1
    assert len(repo.list_dashboard_notifications("clinic-1")) == 1


def test_provider_failure_is_visible_and_does_not_crash() -> None:
    fake_db = _FakeSupabaseForNotifications()
    repo = NotificationRepository(fake_db)  # type: ignore[arg-type]
    sender = _FakeEmailSender(should_fail=True)
    service = NotificationService(repo=repo, email_sender=sender)

    outcome = service.notify_appointment_event(
        clinic_id="clinic-1",
        appointment_id="appt-2",
        event="appointment_cancelled",
        patient_name="Ravi Kumar",
        patient_email="ravi@example.com",
        clinic_name="CallDoc Demo Clinic",
        doctor_name="Dr. Meera Nair",
        slot_label="2026-12-10 10:30 AM",
        idempotency_key="cancel-appt-2",
    )
    assert outcome.email_sent is False
    assert outcome.email_status == "failed"
    assert outcome.dashboard_recorded is True
    assert "outage" in (outcome.error or "").lower()


def test_resend_sender_handles_missing_api_key_safely() -> None:
    cfg = Settings(resend_api_key=None, _env_file=None)
    sender = ResendEmailSender(cfg)
    res = sender.send(
        to_email="asha@example.com",
        subject="Test",
        text_body="Hello",
        idempotency_key="key-1",
    )
    assert res.ok is False
    assert "RESEND_API_KEY" in (res.error or "")


def test_notification_includes_google_calendar_link_and_ics_attachment() -> None:
    from datetime import datetime, timezone
    from app.services.notifications import build_google_calendar_url, build_ics_invite

    start = datetime(2026, 12, 15, 5, 30, tzinfo=timezone.utc)
    end = datetime(2026, 12, 15, 5, 45, tzinfo=timezone.utc)

    gcal_url = build_google_calendar_url(
        title="Doctor Appointment — Dr. Meera Nair",
        starts_at_utc=start,
        ends_at_utc=end,
        details="Booked at CallDoc Demo Clinic",
        location="CallDoc Demo Clinic",
    )
    assert gcal_url.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE")
    assert "20261215T053000Z" in gcal_url

    ics_bytes = build_ics_invite(
        uid="appt-gcal-1@calldoc",
        title="Doctor Appointment — Dr. Meera Nair",
        starts_at_utc=start,
        ends_at_utc=end,
        description="Confirmed appointment",
        location="CallDoc Demo Clinic",
    )
    assert b"BEGIN:VCALENDAR" in ics_bytes
    assert b"BEGIN:VEVENT" in ics_bytes
    assert b"DTSTART:20261215T053000Z" in ics_bytes

    captured: list[dict[str, Any]] = []

    class _RichEmailSender:
        def send(self, *, to_email, subject, text_body, idempotency_key, html_body=None, attachments=None):
            captured.append({"to": to_email, "text": text_body, "html": html_body, "attachments": attachments})
            return EmailDeliveryResult(ok=True, provider_message_id="re_gcal_1")

    fake_db = _FakeSupabaseForNotifications()
    service = NotificationService(repo=NotificationRepository(fake_db), email_sender=_RichEmailSender())  # type: ignore[arg-type]
    outcome = service.notify_appointment_event(
        clinic_id="clinic-1",
        appointment_id="appt-gcal-1",
        event="appointment_confirmed",
        patient_name="Aarav Kulkarni",
        patient_email="aarav@example.com",
        clinic_name="CallDoc Demo Clinic",
        doctor_name="Dr. Meera Nair",
        slot_label="2026-12-15 11:00 AM",
        idempotency_key="booking-appt-gcal-1",
        starts_at_utc=start,
        ends_at_utc=end,
    )
    assert outcome.email_sent is True
    assert "calendar.google.com" in captured[0]["text"]
    assert "calendar.google.com" in (captured[0]["html"] or "")
    assert captured[0]["attachments"][0]["filename"] == "appointment.ics"
