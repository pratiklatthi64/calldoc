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
