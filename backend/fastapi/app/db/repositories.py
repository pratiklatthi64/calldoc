"""Repository boundary for database access (API-03)."""

from typing import Any

from supabase import Client


class ClinicRepository:
    """Encapsulates clinic data access behind a clean repository boundary."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def list_clinics(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return clinic records up to `limit`."""
        response = (
            self._client.table("clinics")
            .select("id, name, phone_number, timezone, created_at")
            .limit(limit)
            .execute()
        )
        return list(response.data or [])

    def get_primary_clinic_and_doctor(self) -> dict[str, Any] | None:
        """Return the active MVP clinic and primary doctor for frontend bootstrap."""
        clinics = self.list_clinics(limit=1)
        if not clinics:
            return None
        clinic = clinics[0]
        doc_resp = (
            self._client.table("doctors")
            .select("id, clinic_id, full_name, specialty, default_slot_minutes, is_active")
            .eq("clinic_id", clinic["id"])
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
        docs = list(doc_resp.data or [])
        if not docs:
            return None
        return {"clinic": clinic, "doctor": docs[0]}

    def list_patients(self, clinic_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """Return active patients for a clinic."""
        response = (
            self._client.table("patients")
            .select("id, clinic_id, full_name, phone, email, created_at")
            .eq("clinic_id", clinic_id)
            .is_("deleted_at", "null")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return list(response.data or [])

    def list_knowledge_chunks(
        self, clinic_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Return knowledge chunks scoped to a clinic without returning vector embeddings."""
        response = (
            self._client.table("clinic_knowledge_chunks")
            .select("id, clinic_id, title, content, created_at")
            .eq("clinic_id", clinic_id)
            .order("created_at", desc=False)
            .limit(limit)
            .execute()
        )
        return list(response.data or [])

    def create_clinic(
        self, name: str, phone_number: str, timezone: str = "Asia/Kolkata"
    ) -> dict[str, Any]:
        """Insert a clinic record and return the created row."""
        response = (
            self._client.table("clinics")
            .insert(
                {
                    "name": name,
                    "phone_number": phone_number,
                    "timezone": timezone,
                }
            )
            .execute()
        )
        rows = list(response.data or [])
        if not rows:
            raise RuntimeError("Clinic insert returned no data")
        return rows[0]

    def delete_clinic(self, clinic_id: str) -> None:
        """Delete a clinic record by ID (used for test cleanup)."""
        self._client.table("clinics").delete().eq("id", clinic_id).execute()


class NotificationRepository:
    """Encapsulates persistence for email and dashboard notifications (NOTIFY-01)."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        """Return an existing notification for this idempotency key, if any."""
        response = (
            self._client.table("notifications")
            .select(
                "id, clinic_id, appointment_id, channel, recipient, status, provider_message_id, idempotency_key, created_at"
            )
            .eq("idempotency_key", idempotency_key)
            .limit(1)
            .execute()
        )
        rows = list(response.data or [])
        return rows[0] if rows else None

    def record_notification(
        self,
        *,
        clinic_id: str,
        appointment_id: str | None,
        channel: str,
        recipient: str,
        status: str,
        idempotency_key: str,
        provider_message_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert a notification row matching public.notifications."""
        response = (
            self._client.table("notifications")
            .insert(
                {
                    "clinic_id": clinic_id,
                    "appointment_id": appointment_id,
                    "channel": channel,
                    "recipient": recipient,
                    "status": status,
                    "provider_message_id": provider_message_id,
                    "idempotency_key": idempotency_key,
                }
            )
            .execute()
        )
        rows = list(response.data or [])
        if not rows:
            raise RuntimeError("Notification insert returned no data")
        return rows[0]

    def update_status(
        self,
        notification_id: str,
        status: str,
        provider_message_id: str | None = None,
    ) -> None:
        """Update notification delivery status and optional provider message ID."""
        payload: dict[str, Any] = {"status": status}
        if provider_message_id is not None:
            payload["provider_message_id"] = provider_message_id
        (
            self._client.table("notifications")
            .update(payload)
            .eq("id", notification_id)
            .execute()
        )

    def list_dashboard_notifications(
        self, clinic_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        """List recent dashboard notifications for a clinic."""
        response = (
            self._client.table("notifications")
            .select(
                "id, clinic_id, appointment_id, channel, recipient, status, idempotency_key, created_at"
            )
            .eq("clinic_id", clinic_id)
            .eq("channel", "dashboard")
            .limit(limit)
            .execute()
        )
        return list(response.data or [])


class BookingConflictError(RuntimeError):
    """Raised when the database blocks an overlapping active appointment (23P01)."""


class IdempotencyUniqueViolationError(RuntimeError):
    """Raised on concurrent insert with the same idempotency_key (23505)."""


class AppointmentRepository:
    """Encapsulates patient, appointment, and audit persistence (API-06 / API-07)."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def get_or_create_patient(
        self,
        *,
        clinic_id: str,
        full_name: str,
        phone: str,
        email: str | None,
    ) -> dict[str, Any]:
        """Find active patient by (clinic_id, phone) or create one."""
        existing = (
            self._client.table("patients")
            .select("id, clinic_id, full_name, phone, email")
            .eq("clinic_id", clinic_id)
            .eq("phone", phone)
            .is_("deleted_at", "null")
            .limit(1)
            .execute()
        )
        rows = list(existing.data or [])
        if rows:
            current = rows[0]
            patch: dict[str, Any] = {}
            if full_name and current.get("full_name") != full_name:
                patch["full_name"] = full_name
            if email and current.get("email") != email:
                patch["email"] = email
            if patch:
                updated = (
                    self._client.table("patients")
                    .update(patch)
                    .eq("id", str(current["id"]))
                    .execute()
                )
                updated_rows = list(updated.data or [])
                if updated_rows:
                    return updated_rows[0]
                return {**current, **patch}
            return current

        inserted = (
            self._client.table("patients")
            .insert(
                {
                    "clinic_id": clinic_id,
                    "full_name": full_name,
                    "phone": phone,
                    "email": email,
                }
            )
            .execute()
        )
        created = list(inserted.data or [])
        if not created:
            raise RuntimeError("Patient insert returned no data")
        return created[0]

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        """Look up an existing appointment by idempotency_key."""
        response = (
            self._client.table("appointments")
            .select(
                "id, clinic_id, doctor_id, patient_id, starts_at, ends_at, status, booking_source, idempotency_key, reason_summary, created_at"
            )
            .eq("idempotency_key", idempotency_key)
            .limit(1)
            .execute()
        )
        rows = list(response.data or [])
        return rows[0] if rows else None

    def create_appointment(
        self,
        *,
        clinic_id: str,
        doctor_id: str,
        patient_id: str,
        starts_at_iso: str,
        ends_at_iso: str,
        status: str,
        booking_source: str,
        idempotency_key: str | None,
        reason_summary: str | None,
    ) -> dict[str, Any]:
        """Insert an appointment, translating Postgres exclusion/unique errors."""
        payload: dict[str, Any] = {
            "clinic_id": clinic_id,
            "doctor_id": doctor_id,
            "patient_id": patient_id,
            "starts_at": starts_at_iso,
            "ends_at": ends_at_iso,
            "status": status,
            "booking_source": booking_source,
            "reason_summary": reason_summary,
        }
        if idempotency_key is not None:
            payload["idempotency_key"] = idempotency_key

        try:
            response = self._client.table("appointments").insert(payload).execute()
        except Exception as exc:  # noqa: BLE001
            err_text = str(exc)
            if "23P01" in err_text or "no_overlapping_active_appointments" in err_text:
                raise BookingConflictError(
                    "Slot was booked concurrently by another request."
                ) from exc
            if "23505" in err_text and "idempotency_key" in err_text:
                raise IdempotencyUniqueViolationError(
                    "Concurrent duplicate idempotency_key."
                ) from exc
            raise

        rows = list(response.data or [])
        if not rows:
            raise RuntimeError("Appointment insert returned no data")
        return rows[0]

    def record_audit_event(
        self,
        *,
        clinic_id: str,
        actor_type: str,
        action: str,
        entity_type: str,
        entity_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Append an audit event row."""
        self._client.table("audit_events").insert(
            {
                "clinic_id": clinic_id,
                "actor_type": actor_type,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "metadata": metadata or {},
            }
        ).execute()

    def get_appointment_by_id(self, appointment_id: str) -> dict[str, Any] | None:
        """Fetch an appointment row by UUID."""
        response = (
            self._client.table("appointments")
            .select(
                "id, clinic_id, doctor_id, patient_id, starts_at, ends_at, status, booking_source, idempotency_key, reason_summary, created_at"
            )
            .eq("id", appointment_id)
            .limit(1)
            .execute()
        )
        rows = list(response.data or [])
        return rows[0] if rows else None

    def get_patient_by_id(self, patient_id: str) -> dict[str, Any] | None:
        """Fetch a patient row by UUID."""
        response = (
            self._client.table("patients")
            .select("id, clinic_id, full_name, phone, email")
            .eq("id", patient_id)
            .limit(1)
            .execute()
        )
        rows = list(response.data or [])
        return rows[0] if rows else None

    def list_appointments(
        self,
        *,
        clinic_id: str,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
        doctor_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return paginated appointments for a clinic."""
        query = (
            self._client.table("appointments")
            .select(
                "id, clinic_id, doctor_id, patient_id, starts_at, ends_at, status, booking_source, reason_summary, created_at",
                count="exact",
            )
            .eq("clinic_id", clinic_id)
        )
        if status is not None:
            query = query.eq("status", status)
        if doctor_id is not None:
            query = query.eq("doctor_id", doctor_id)

        offset = (page - 1) * page_size
        response = (
            query.order("starts_at", desc=False)
            .range(offset, offset + page_size - 1)
            .execute()
        )
        rows = list(response.data or [])
        total = response.count if getattr(response, "count", None) is not None else len(rows)
        return rows, int(total)

    def update_appointment(
        self, appointment_id: str, updates: dict[str, Any]
    ) -> dict[str, Any]:
        """Update an appointment, translating Postgres double-booking errors."""
        try:
            response = (
                self._client.table("appointments")
                .update(updates)
                .eq("id", appointment_id)
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            err_text = str(exc)
            if "23P01" in err_text or "no_overlapping_active_appointments" in err_text:
                raise BookingConflictError(
                    "Requested reschedule slot overlaps an existing booking."
                ) from exc
            raise

        rows = list(response.data or [])
        if not rows:
            raise RuntimeError("Appointment update returned no data")
        return rows[0]


class SchedulingRepository:
    """Encapsulates clinic/doctor schedules and appointment queries (API-05 to API-07)."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def get_doctor_with_clinic(self, doctor_id: str) -> dict[str, Any] | None:
        """Fetch an active doctor along with their clinic timezone."""
        doc_resp = (
            self._client.table("doctors")
            .select("id, clinic_id, full_name, specialty, default_slot_minutes, is_active")
            .eq("id", doctor_id)
            .limit(1)
            .execute()
        )
        docs = list(doc_resp.data or [])
        if not docs or not docs[0].get("is_active", True):
            return None
        doctor = docs[0]

        clinic_resp = (
            self._client.table("clinics")
            .select("id, name, timezone")
            .eq("id", doctor["clinic_id"])
            .limit(1)
            .execute()
        )
        clinics = list(clinic_resp.data or [])
        if not clinics:
            return None

        return {
            **doctor,
            "clinic_name": clinics[0]["name"],
            "timezone": clinics[0]["timezone"],
        }

    def list_doctor_schedules(self, doctor_id: str) -> list[dict[str, Any]]:
        """Return recurring weekly schedule rows for a doctor."""
        response = (
            self._client.table("doctor_schedules")
            .select("id, doctor_id, day_of_week, start_time, end_time, is_available")
            .eq("doctor_id", doctor_id)
            .execute()
        )
        return list(response.data or [])

    def list_appointments_in_range(
        self, doctor_id: str, window_start_iso: str, window_end_iso: str
    ) -> list[dict[str, Any]]:
        """Return appointments overlapping [window_start_iso, window_end_iso)."""
        response = (
            self._client.table("appointments")
            .select(
                "id, clinic_id, doctor_id, patient_id, starts_at, ends_at, status, booking_source, reason_summary, created_at"
            )
            .eq("doctor_id", doctor_id)
            .lt("starts_at", window_end_iso)
            .gt("ends_at", window_start_iso)
            .execute()
        )
        return list(response.data or [])
