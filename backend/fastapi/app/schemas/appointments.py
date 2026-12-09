"""Pydantic schemas for availability and appointments (API-05 to API-07)."""

from datetime import date as dt_date
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SlotOut(BaseModel):
    startsAt: datetime
    endsAt: datetime


class AvailabilityResponse(BaseModel):
    clinicId: UUID
    doctorId: UUID
    date: dt_date
    timezone: str
    slotMinutes: int
    slots: list[SlotOut] = Field(default_factory=list)


AppointmentStatusLiteral = Literal[
    "requested", "confirmed", "cancelled", "completed", "no_show"
]
BookingSourceLiteral = Literal["web", "voice", "staff"]


class PatientInput(BaseModel):
    fullName: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=7, max_length=32)
    email: str | None = Field(default=None, max_length=254)


class CreateAppointmentRequest(BaseModel):
    doctorId: UUID
    patient: PatientInput
    startsAt: datetime
    endsAt: datetime
    bookingSource: BookingSourceLiteral
    reasonSummary: str | None = Field(default=None, max_length=300)


class AppointmentOut(BaseModel):
    id: UUID
    clinicId: UUID
    doctorId: UUID
    patientId: UUID
    startsAt: datetime
    endsAt: datetime
    status: AppointmentStatusLiteral
    bookingSource: BookingSourceLiteral
    reasonSummary: str | None = None
    createdAt: datetime


class UpdateAppointmentRequest(BaseModel):
    status: AppointmentStatusLiteral | None = None
    startsAt: datetime | None = None
    endsAt: datetime | None = None
    reasonSummary: str | None = Field(default=None, max_length=300)


class PaginationMeta(BaseModel):
    page: int
    pageSize: int
    totalItems: int
    totalPages: int


class AppointmentListResponse(BaseModel):
    data: list[AppointmentOut]
    pagination: PaginationMeta
