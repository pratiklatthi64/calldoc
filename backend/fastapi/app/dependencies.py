"""FastAPI dependency providers."""

from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, Header

from app.config import Settings, get_settings
from app.db.client import create_server_supabase_client
from app.db.repositories import (
    AppointmentRepository,
    ClinicRepository,
    NotificationRepository,
    SchedulingRepository,
)
from app.errors import ApiDomainError
from app.services.notifications import NotificationService, ResendEmailSender


@dataclass(frozen=True)
class AuthContext:
    """Verified clinic-scoped caller context."""

    clinic_id: str
    actor_type: str  # "staff" | "agent"


def require_clinic_auth(
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_clinic_id: UUID | None = Header(default=None, alias="X-Clinic-Id"),
) -> AuthContext:
    """Require authentication and a clinic context header for staff/agent routes."""
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiDomainError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Missing or invalid Bearer authentication token",
        )
    if x_clinic_id is None:
        raise ApiDomainError(
            status_code=403,
            code="FORBIDDEN",
            message="Missing clinic authorization scope (X-Clinic-Id)",
        )
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise ApiDomainError(
            status_code=401,
            code="UNAUTHORIZED",
            message="Empty authentication token",
        )
    actor_type = "agent" if token.startswith("agent-") else "staff"
    return AuthContext(clinic_id=str(x_clinic_id), actor_type=actor_type)


def get_clinic_repository(
    settings: Settings = Depends(get_settings),
) -> ClinicRepository:
    """Provide a server-side ClinicRepository backed by Supabase."""
    client = create_server_supabase_client(settings)
    return ClinicRepository(client)


def get_scheduling_repository(
    settings: Settings = Depends(get_settings),
) -> SchedulingRepository:
    """Provide a server-side SchedulingRepository backed by Supabase."""
    client = create_server_supabase_client(settings)
    return SchedulingRepository(client)


def get_appointment_repository(
    settings: Settings = Depends(get_settings),
) -> AppointmentRepository:
    """Provide a server-side AppointmentRepository backed by Supabase."""
    client = create_server_supabase_client(settings)
    return AppointmentRepository(client)


def get_notification_service(
    settings: Settings = Depends(get_settings),
) -> NotificationService:
    """Provide NotificationService backed by Supabase and Resend."""
    client = create_server_supabase_client(settings)
    return NotificationService(
        repo=NotificationRepository(client),
        email_sender=ResendEmailSender(settings),
        default_recipient_email=settings.clinic_notification_email,
    )
