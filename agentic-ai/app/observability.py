"""LangSmith tracing and telemetry helpers for CallDoc agents."""

from __future__ import annotations

import os
from typing import Any, Callable, Literal, TypeVar

from langsmith import traceable
from langsmith.run_helpers import get_current_run_tree

RunTypeLiteral = Literal["tool", "chain", "llm", "retriever", "embedding", "prompt", "parser"]
F = TypeVar("F", bound=Callable[..., Any])


def langsmith_status() -> dict[str, Any]:
    """Return non-secret LangSmith configuration status."""
    api_key = (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY") or "").strip()
    has_key = bool(api_key and "<your-" not in api_key)
    tracing_raw = (
        os.getenv("LANGSMITH_TRACING")
        or os.getenv("LANGCHAIN_TRACING_V2")
        or "false"
    ).strip().lower()
    agent_id = (os.getenv("LANGSMITH_AGENT_ID") or "").strip() or None
    agent_env = (os.getenv("LANGSMITH_AGENT_ENVIRONMENT") or "").strip() or None
    project = (os.getenv("LANGSMITH_PROJECT") or os.getenv("LANGCHAIN_PROJECT") or "").strip() or None
    address_mode = "agent" if (agent_id and agent_env) else "project"
    address_conflict = bool(agent_id and agent_env and project)
    return {
        "enabled": tracing_raw in ("true", "1", "yes") and has_key and not address_conflict,
        "tracing_flag": tracing_raw in ("true", "1", "yes"),
        "has_api_key": has_key,
        "address_mode": address_mode,
        "agent_id": agent_id,
        "agent_environment": agent_env,
        "project": project or ("calldoc-dev" if address_mode == "project" else None),
        "address_conflict": address_conflict,
        "endpoint": os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com"),
    }


def record_session_metadata(
    *,
    session_id: str,
    channel: str | None = None,
    language: str | None = None,
) -> None:
    """Attach conversation thread_id and channel metadata to the active LangSmith run."""
    run = get_current_run_tree()
    if run is None:
        return
    meta: dict[str, Any] = {"session_id": session_id, "thread_id": session_id}
    if channel:
        meta["channel"] = channel
    if language:
        meta["language"] = language
    run.add_metadata(meta)


def _sanitize_value(val: Any) -> Any:
    if isinstance(val, (bytes, bytearray)):
        return f"<{len(val)} bytes>"
    if isinstance(val, dict):
        return {k: _sanitize_value(v) for k, v in val.items()}
    return val


def _sanitize_inputs(inputs: dict[str, Any]) -> dict[str, Any]:
    return {k: _sanitize_value(v) for k, v in inputs.items()}


def _sanitize_outputs(outputs: Any) -> Any:
    if hasattr(outputs, "model_dump"):
        data = outputs.model_dump()
        return _sanitize_value(data)
    return _sanitize_value(outputs)


def traceable_span(
    name: str,
    run_type: RunTypeLiteral = "chain",
    *,
    redact_bytes: bool = False,
) -> Callable[[F], F]:
    """Wrap functions with LangSmith @traceable while stripping raw audio blobs when requested."""
    kwargs: dict[str, Any] = {"name": name, "run_type": run_type}
    if redact_bytes:
        kwargs["process_inputs"] = _sanitize_inputs
        kwargs["process_outputs"] = _sanitize_outputs
    return traceable(**kwargs)  # type: ignore[return-value]


def record_llm_metadata(*, model: str, resp_json: dict[str, Any] | None = None) -> None:
    """Attach model and token-usage metadata to the active LangSmith LLM run span."""
    run = get_current_run_tree()
    if run is None:
        return
    metadata: dict[str, Any] = {"ls_model_name": model, "ls_provider": "groq_openai_compat"}
    if isinstance(resp_json, dict) and isinstance(resp_json.get("usage"), dict):
        usage = resp_json["usage"]
        metadata["usage_metadata"] = {
            "input_tokens": int(usage.get("prompt_tokens") or 0),
            "output_tokens": int(usage.get("completion_tokens") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
        }
    run.add_metadata(metadata)
