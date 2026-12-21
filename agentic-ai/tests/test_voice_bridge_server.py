"""Tests for the standalone agentic-ai HTTP voice bridge server."""

import base64
import threading

import httpx

from app.voice.bridge_server import create_bridge_server


class _FakeBridge:
    def __init__(self) -> None:
        self.turns: list[tuple[str, bytes]] = []

    def get_greeting_pcm(self) -> bytes:
        return b"\x01\x02" * 400

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes:
        self.turns.append((session_id, pcm_bytes))
        return b"\x03\x04" * 500

    def handle_chat_turn(self, session_id: str, message: str) -> dict:
        return {
            "session_id": session_id,
            "reply_text": f"Echo: {message}",
            "pending_confirmation": False,
            "escalated": False,
            "intent": "clinic_info",
        }


def test_bridge_server_health_greeting_and_turn() -> None:
    fake = _FakeBridge()
    server = create_bridge_server(host="127.0.0.1", port=0, handler=fake)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        with httpx.Client(trust_env=False, timeout=5.0) as client:
            health = client.get(f"{base_url}/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"

            greeting = client.get(f"{base_url}/voice/greeting")
            assert greeting.status_code == 200
            assert base64.b64decode(greeting.json()["pcm_b64"]) == b"\x01\x02" * 400

            turn = client.post(
                f"{base_url}/voice/turn",
                json={
                    "session_id": "call-bridge-1",
                    "pcm_b64": base64.b64encode(b"\x05" * 1600).decode("ascii"),
                },
            )
            assert turn.status_code == 200
            assert base64.b64decode(turn.json()["pcm_b64"]) == b"\x03\x04" * 500

        assert fake.turns == [("call-bridge-1", b"\x05" * 1600)]
    finally:
        server.shutdown()
        server.server_close()


def test_bridge_server_chat_turn() -> None:
    fake = _FakeBridge()
    server = create_bridge_server(host="127.0.0.1", port=0, handler=fake)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        with httpx.Client(trust_env=False, timeout=5.0) as client:
            chat = client.post(
                f"{base_url}/chat/turn",
                json={"session_id": "web-chat-1", "message": "What are clinic hours?"},
            )
            assert chat.status_code == 200
            body = chat.json()
            assert body["reply_text"] == "Echo: What are clinic hours?"
            assert body["intent"] == "clinic_info"
    finally:
        server.shutdown()
        server.server_close()
