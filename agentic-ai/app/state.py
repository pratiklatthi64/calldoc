"""Minimal, PII-minimized LangGraph state and Sarvam-ready turn schemas."""

from typing import Any, Literal, TypedDict

from pydantic import BaseModel


class ReceptionState(TypedDict, total=False):
    """LangGraph StateGraph state for CallDoc's AI receptionist."""

    session_id: str
    channel: Literal["web", "voice"]
    language: str
    user_text: str

    intent: str | None
    patient_name: str | None
    patient_phone: str | None
    requested_date: str | None
    selected_slot: dict[str, str] | None
    reason_summary: str | None

    clarification_count: int
    history: list[dict[str, str]]
    safety_block: str | None  # "emergency" | "clinical" | "injection" | None
    confirmed: bool | None
    escalated: bool
    escalation_reason: str | None
    last_tool_result: dict[str, Any] | None
    final_reply: str


class TurnResponse(BaseModel):
    """Provider-neutral turn response ready for web chat or Sarvam TTS."""

    session_id: str
    channel: Literal["web", "voice"]
    language: str
    reply_text: str
    pending_confirmation: bool = False
    escalated: bool = False
    intent: str | None = None
    booking_receipt: dict[str, Any] | None = None
    end_call: bool = False
