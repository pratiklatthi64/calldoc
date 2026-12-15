"""Clinic AI assistant chat endpoint forwarding to the agentic-ai bridge."""

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.routers.exotel_ws import get_exotel_voice_handler

router = APIRouter(prefix="/api/v1", tags=["chat"])


class ChatTurnRequest(BaseModel):
    sessionId: str = Field(..., min_length=1, max_length=120)
    message: str = Field(..., min_length=1, max_length=1000)


class ChatTurnResponse(BaseModel):
    sessionId: str
    replyText: str
    pendingConfirmation: bool = False
    escalated: bool = False
    intent: str | None = None


@router.post("/chat", response_model=ChatTurnResponse)
async def chat_turn(payload: ChatTurnRequest) -> ChatTurnResponse:
    """Process one conversational chatbot turn through the LangGraph receptionist."""
    handler = get_exotel_voice_handler()
    chat_fn = getattr(handler, "handle_chat_turn", None)
    if chat_fn is None:
        return ChatTurnResponse(
            sessionId=payload.sessionId,
            replyText=(
                "The live AI chatbot bridge is currently offline. "
                "Start the backend voice-bridge service to enable live answers and bookings."
            ),
        )

    result = await asyncio.to_thread(chat_fn, payload.sessionId, payload.message)
    return ChatTurnResponse(
        sessionId=str(result.get("session_id") or payload.sessionId),
        replyText=str(result.get("reply_text") or ""),
        pendingConfirmation=bool(result.get("pending_confirmation", False)),
        escalated=bool(result.get("escalated", False)),
        intent=result.get("intent"),
    )
