"""Tests for POST /api/v1/chat endpoint forwarding to the agentic bridge."""

import json

import httpx
from fastapi.testclient import TestClient

from app.main import app
from app.routers.exotel_ws import get_exotel_voice_handler, set_exotel_voice_handler
from app.services.exotel_voice import FallbackExotelVoiceHandler, HttpExotelVoiceHandler


def test_chat_endpoint_forwards_to_bridge_and_handles_offline() -> None:
    def _mock_bridge(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/chat/turn":
            body = json.loads(request.content.decode("utf-8"))
            assert body["session_id"] == "chat-s1"
            assert body["message"] == "What are clinic hours?"
            return httpx.Response(
                200,
                json={
                    "session_id": "chat-s1",
                    "reply_text": "We are open Monday to Saturday, 9:00 AM to 6:00 PM.",
                    "pending_confirmation": False,
                    "escalated": False,
                    "intent": "clinic_info",
                },
            )
        return httpx.Response(404)

    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(
        HttpExotelVoiceHandler(
            "http://bridge.local",
            client=httpx.Client(transport=httpx.MockTransport(_mock_bridge)),
        )
    )
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/chat",
            json={"sessionId": "chat-s1", "message": "What are clinic hours?"},
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload["sessionId"] == "chat-s1"
        assert "9:00 AM to 6:00 PM" in payload["replyText"]
        assert payload["pendingConfirmation"] is False
        assert payload["escalated"] is False
        assert payload["intent"] == "clinic_info"

        # Offline fallback returns safe non-crashing response
        set_exotel_voice_handler(FallbackExotelVoiceHandler())
        offline = client.post(
            "/api/v1/chat",
            json={"sessionId": "chat-s2", "message": "Hello"},
        )
        assert offline.status_code == 200
        assert "offline" in offline.json()["replyText"].lower()
    finally:
        set_exotel_voice_handler(prev)
