"""Tests for AI-06 clinician patient history summary workflow."""

from app.summary.patient_summary import PatientRecordItem, summarize_patient_history


def test_summary_uses_only_authorized_records_and_includes_citations() -> None:
    records = [
        PatientRecordItem(
            record_id="appt-1",
            clinic_id="clinic-1",
            patient_id="pat-A",
            record_type="appointment",
            date="2026-12-10",
            summary="Routine checkup",
            status="confirmed",
        ),
        PatientRecordItem(
            record_id="call-1",
            clinic_id="clinic-1",
            patient_id="pat-A",
            record_type="call_log",
            date="2026-12-08",
            summary="Confirmed morning slot preference via voice.",
            status="completed",
        ),
        # Unauthorized records (different patient & different clinic)
        PatientRecordItem(
            record_id="appt-other-pat",
            clinic_id="clinic-1",
            patient_id="pat-B",
            record_type="appointment",
            date="2026-12-10",
            summary="Private Patient B visit",
            status="confirmed",
        ),
        PatientRecordItem(
            record_id="appt-other-clinic",
            clinic_id="clinic-2",
            patient_id="pat-A",
            record_type="appointment",
            date="2026-12-10",
            summary="Other clinic record",
            status="confirmed",
        ),
    ]

    res = summarize_patient_history(clinic_id="clinic-1", patient_id="pat-A", records=records)
    assert res.has_records is True
    assert "not a medical diagnosis" in res.disclaimer.lower()
    assert len(res.entries) == 2
    joined = "\n".join(res.entries)
    assert "appt-1" in joined and "2026-12-10" in joined
    assert "call-1" in joined and "2026-12-08" in joined
    assert "Private Patient B" not in joined
    assert "Other clinic record" not in joined


def test_summary_handles_missing_records_honestly() -> None:
    res = summarize_patient_history(clinic_id="clinic-1", patient_id="pat-none", records=[])
    assert res.has_records is False
    assert res.entries == []
    assert any("no authorized" in w.lower() for w in res.warnings)


def test_summary_flags_conflicting_and_stale_records() -> None:
    records = [
        PatientRecordItem(
            record_id="appt-old",
            clinic_id="clinic-1",
            patient_id="pat-A",
            record_type="appointment",
            date="2025-01-15",
            summary="Initial visit",
            status="completed",
            is_stale=True,
        ),
        PatientRecordItem(
            record_id="appt-c1",
            clinic_id="clinic-1",
            patient_id="pat-A",
            record_type="appointment",
            date="2026-12-10",
            summary="Morning booking",
            status="confirmed",
        ),
        PatientRecordItem(
            record_id="appt-c2",
            clinic_id="clinic-1",
            patient_id="pat-A",
            record_type="appointment",
            date="2026-12-10",
            summary="Same-day cancellation log",
            status="cancelled",
        ),
    ]

    res = summarize_patient_history(clinic_id="clinic-1", patient_id="pat-A", records=records)
    assert res.has_records is True
    assert any("stale" in w.lower() for w in res.warnings)
    assert any("conflicting" in w.lower() for w in res.warnings)
