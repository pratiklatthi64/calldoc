"""Authorized, source-cited administrative patient history summary (AI-06)."""

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from app.observability import traceable_span

_CLINICIAN_DISCLAIMER = (
    "For clinician review only: administrative visit and call summary. "
    "Not a medical diagnosis or treatment recommendation."
)


class PatientRecordItem(BaseModel):
    """Authorized administrative record from appointments or call_logs."""

    record_id: str
    clinic_id: str
    patient_id: str
    record_type: Literal["appointment", "call_log"]
    date: str  # YYYY-MM-DD
    summary: str
    status: str | None = None
    is_stale: bool = False


class PatientSummaryResponse(BaseModel):
    clinic_id: str
    patient_id: str
    disclaimer: str = _CLINICIAN_DISCLAIMER
    entries: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    has_records: bool = False


@traceable_span("calldoc.patient.summary", run_type="chain")
def summarize_patient_history(
    clinic_id: str,
    patient_id: str,
    records: list[PatientRecordItem],
) -> PatientSummaryResponse:
    """Build a concise, source-cited summary strictly from authorized records."""
    # 1. Enforce clinic + patient boundary before summarizing
    authorized = [
        r for r in records if r.clinic_id == clinic_id and r.patient_id == patient_id
    ]
    if not authorized:
        return PatientSummaryResponse(
            clinic_id=clinic_id,
            patient_id=patient_id,
            entries=[],
            warnings=["No authorized appointment or call records found for this patient."],
            has_records=False,
        )

    authorized.sort(key=lambda r: r.date, reverse=True)

    entries: list[str] = []
    warnings: list[str] = []
    statuses_by_date: dict[str, set[str]] = defaultdict(set)

    for rec in authorized:
        status_part = f" ({rec.status})" if rec.status else ""
        stale_tag = " [STALE]" if rec.is_stale else ""
        entries.append(
            f"[{rec.date} | {rec.record_type} | {rec.record_id}]{status_part}{stale_tag}: {rec.summary}"
        )
        if rec.is_stale:
            warnings.append(
                f"Record {rec.record_id} ({rec.date}) is marked stale and may be outdated."
            )
        if rec.record_type == "appointment" and rec.status:
            statuses_by_date[rec.date].add(rec.status)

    for date_str, statuses in statuses_by_date.items():
        if len(statuses) > 1 and "confirmed" in statuses and "cancelled" in statuses:
            warnings.append(
                f"Conflicting appointment statuses found on {date_str} ({', '.join(sorted(statuses))}); verify before visit."
            )

    return PatientSummaryResponse(
        clinic_id=clinic_id,
        patient_id=patient_id,
        entries=entries,
        warnings=warnings,
        has_records=True,
    )
