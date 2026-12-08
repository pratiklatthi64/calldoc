"""Tests for AI-05 access-filtered, grounded, freshness-aware clinic RAG."""

from app.graph import ReceptionSessionRunner
from app.rag.retriever import ClinicKnowledgeRetriever, KnowledgeChunk
from app.tools.mock_tools import MockClinicBackend


def test_rag_returns_source_grounded_clinic_info() -> None:
    runner = ReceptionSessionRunner()
    res = runner.handle_turn(
        session_id="rag-hours-1",
        user_text="What are your clinic hours?",
        channel="voice",
    )
    assert "9:00 AM to 6:00 PM" in res.reply_text
    assert "Source: Clinic Hours" in res.reply_text
    assert "search_clinic_info" in runner.backend.tool_calls


def test_rag_blocks_wrong_patient_and_cross_clinic_access() -> None:
    chunks = [
        KnowledgeChunk(
            id="pat-b-note",
            clinic_id="clinic-demo-1",
            patient_id="patient-B",
            title="Patient B Note",
            content="Patient B private follow-up instruction.",
            is_active=True,
        ),
        KnowledgeChunk(
            id="other-clinic",
            clinic_id="clinic-other",
            patient_id=None,
            title="Other Clinic Hours",
            content="Other clinic is open 24 hours.",
            is_active=True,
        ),
    ]
    retriever = ClinicKnowledgeRetriever(chunks=chunks)

    # Patient A must not see Patient B's chunk
    wrong_patient = retriever.search(
        query="follow-up instruction", clinic_id="clinic-demo-1", patient_id="patient-A"
    )
    assert wrong_patient.grounded is False

    # Clinic demo-1 must not see clinic-other's chunk
    wrong_clinic = retriever.search(
        query="open 24 hours", clinic_id="clinic-demo-1", patient_id="patient-A"
    )
    assert wrong_clinic.grounded is False


def test_rag_abstains_when_no_evidence_exists() -> None:
    retriever = ClinicKnowledgeRetriever()
    res = retriever.search(query="Do you perform MRI scans?", clinic_id="clinic-demo-1")
    assert res.grounded is False
    assert "do not have verified clinic information" in res.answer.lower()


def test_rag_ignores_outdated_superseded_chunks() -> None:
    chunks = [
        KnowledgeChunk(
            id="hours-old",
            clinic_id="clinic-demo-1",
            title="Old Hours",
            content="The clinic is open Sundays only.",
            is_active=False,
        ),
        KnowledgeChunk(
            id="hours-new",
            clinic_id="clinic-demo-1",
            title="Updated Hours",
            content="The clinic is open Monday to Saturday from 9:00 AM to 6:00 PM.",
            is_active=True,
        ),
    ]
    retriever = ClinicKnowledgeRetriever(chunks=chunks)
    res = retriever.search(query="When is the clinic open?", clinic_id="clinic-demo-1")
    assert res.grounded is True
    assert "Monday to Saturday" in res.answer
    assert "Sundays only" not in res.answer


def test_availability_uses_transactional_tool_not_rag() -> None:
    backend = MockClinicBackend()
    runner = ReceptionSessionRunner(backend=backend)
    res = runner.handle_turn(
        session_id="rag-avail-boundary",
        user_text="Check availability for 2026-12-10",
    )
    assert "check_availability" in backend.tool_calls
    assert "search_clinic_info" not in backend.tool_calls
    assert "10:00 AM" in res.reply_text
