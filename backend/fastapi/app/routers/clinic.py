"""Clinic context and patient directory endpoints for UI-03 and UI-04."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.db.repositories import ClinicRepository
from app.dependencies import AuthContext, get_clinic_repository, require_clinic_auth
from app.errors import ApiDomainError

router = APIRouter(prefix="/api/v1", tags=["clinic"])


class ClinicContextOut(BaseModel):
    clinicId: UUID
    clinicName: str
    clinicPhone: str
    timezone: str
    doctorId: UUID
    doctorName: str
    specialty: str
    slotMinutes: int


class PatientOut(BaseModel):
    id: UUID
    clinicId: UUID
    fullName: str
    phone: str
    email: str | None = None
    createdAt: datetime


class KnowledgeChunkOut(BaseModel):
    id: UUID
    clinicId: UUID
    title: str
    content: str
    createdAt: datetime


@router.get("/clinic-context", response_model=ClinicContextOut)
def get_clinic_context(
    repo: ClinicRepository = Depends(get_clinic_repository),
) -> ClinicContextOut:
    """Return active MVP clinic and doctor details without exposing secrets."""
    bundle = repo.get_primary_clinic_and_doctor()
    if not bundle:
        raise ApiDomainError(
            status_code=404,
            code="NOT_FOUND",
            message="No active clinic or doctor configured",
        )
    clinic = bundle["clinic"]
    doctor = bundle["doctor"]
    return ClinicContextOut(
        clinicId=UUID(str(clinic["id"])),
        clinicName=str(clinic["name"]),
        clinicPhone=str(clinic["phone_number"]),
        timezone=str(clinic["timezone"]),
        doctorId=UUID(str(doctor["id"])),
        doctorName=str(doctor["full_name"]),
        specialty=str(doctor["specialty"]),
        slotMinutes=int(doctor["default_slot_minutes"]),
    )


@router.get("/patients", response_model=list[PatientOut])
def list_patients(
    auth: AuthContext = Depends(require_clinic_auth),
    repo: ClinicRepository = Depends(get_clinic_repository),
) -> list[PatientOut]:
    """Return active synthetic/clinic patients scoped to the authenticated clinic."""
    rows = repo.list_patients(clinic_id=auth.clinic_id)
    return [
        PatientOut(
            id=UUID(str(r["id"])),
            clinicId=UUID(str(r["clinic_id"])),
            fullName=str(r["full_name"]),
            phone=str(r["phone"]),
            email=r.get("email"),
            createdAt=r["created_at"],
        )
        for r in rows
    ]


@router.get("/knowledge/chunks", response_model=list[KnowledgeChunkOut])
def list_knowledge_chunks(
    auth: AuthContext = Depends(require_clinic_auth),
    repo: ClinicRepository = Depends(get_clinic_repository),
) -> list[KnowledgeChunkOut]:
    """Return clinic knowledge chunks scoped to the authenticated clinic."""
    rows = repo.list_knowledge_chunks(clinic_id=auth.clinic_id)
    return [
        KnowledgeChunkOut(
            id=UUID(str(r["id"])),
            clinicId=UUID(str(r["clinic_id"])),
            title=str(r["title"]),
            content=str(r["content"]),
            createdAt=r["created_at"],
        )
        for r in rows
    ]
