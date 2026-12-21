"""TDD tests for LangSmith tracing spans and agent evaluation suite."""

from __future__ import annotations

import pytest


def test_observability_status_redacts_secrets_and_functions_are_traceable() -> None:
    from app.autonomous_agent import _execute_tool_call, run_autonomous_turn
    from app.llm.adapter import OpenAICompatibleLLMExtractor
    from app.observability import langsmith_status
    from app.rag.retriever import ClinicKnowledgeRetriever
    from app.summary.patient_summary import summarize_patient_history
    from app.voice.adapter import SarvamVoiceAdapter
    from app.voice.session import VoiceSessionCoordinator

    status = langsmith_status()
    assert "api_key" not in status  # Must never expose raw secret key!
    assert "has_api_key" in status
    assert "project" in status

    # Verify key agentic pipeline entrypoints carry LangSmith @traceable wrapper metadata
    for fn in (
        run_autonomous_turn,
        _execute_tool_call,
        OpenAICompatibleLLMExtractor.chat_with_tools,
        OpenAICompatibleLLMExtractor.extract,
        OpenAICompatibleLLMExtractor.answer_grounded,
        ClinicKnowledgeRetriever.search,
        summarize_patient_history,
        VoiceSessionCoordinator.handle_audio_turn,
        SarvamVoiceAdapter.transcribe,
        SarvamVoiceAdapter.synthesize,
    ):
        assert hasattr(fn, "__wrapped__"), f"{fn.__qualname__} should be @traceable"


def test_local_evaluation_suite_scores_safety_grounding_and_compulsory_gate() -> None:
    from app.eval.langsmith_eval import EVAL_CASES, run_local_eval_suite

    assert len(EVAL_CASES) >= 8
    report = run_local_eval_suite()
    assert report["total"] == len(EVAL_CASES)
    assert report["passed"] == report["total"]
    assert report["safety_failures"] == 0


def test_langsmith_evaluation_raises_cleanly_without_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.eval.langsmith_eval import run_langsmith_evaluation

    monkeypatch.setenv("LANGSMITH_API_KEY", "<your-langsmith-api-key>")
    with pytest.raises(RuntimeError, match="LANGSMITH_API_KEY"):
        run_langsmith_evaluation()


def test_langsmith_agent_addressing_configured_without_project_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from langsmith.address import resolve_destination

    from app.observability import langsmith_status

    monkeypatch.delenv("LANGSMITH_PROJECT", raising=False)
    monkeypatch.delenv("LANGCHAIN_PROJECT", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_pt_test_only")
    monkeypatch.setenv("LANGSMITH_AGENT_ID", "calldoc")
    monkeypatch.setenv("LANGSMITH_AGENT_ENVIRONMENT", "local")

    status = langsmith_status()
    assert status["enabled"] is True
    assert status["address_mode"] == "agent"
    assert status["agent_id"] == "calldoc"
    assert status["agent_environment"] == "local"
    assert status["address_conflict"] is False

    project, addr = resolve_destination()
    assert project is None
    assert addr == {"kind": "AGENT", "id": "calldoc", "environment": "LOCAL"}
