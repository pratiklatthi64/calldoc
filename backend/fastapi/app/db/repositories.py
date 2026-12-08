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
