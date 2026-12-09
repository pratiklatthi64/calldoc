"""Tests for VOICE-03 Exotel WebSocket bridge and 320-byte PCM chunking."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.exotel_ws import (
    get_exotel_voice_handler,
    set_exotel_voice_handler,
)
from app.services.exotel_voice import (
    EXOTEL_ALIGNMENT_BYTES,
    FallbackExotelVoiceHandler,
    chunk_pcm_for_exotel,
    pcm16_to_wav_bytes,
)


class _FakeExotelVoiceHandler:
    def __init__(self) -> None:
        self.received_sessions: list[tuple[str, int]] = []

    def get_greeting_pcm(self) -> bytes:
        # 500 bytes -> should be padded to 640 bytes (2 * 320)
        return b"\x01" * 500

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes:
        self.received_sessions.append((session_id, len(pcm_bytes)))
        return b"\x02" * 3500  # 2 packets (3200 + 320 aligned)


def test_chunk_pcm_for_exotel_enforces_320_byte_alignment() -> None:
    assert chunk_pcm_for_exotel(b"") == []

    chunks = chunk_pcm_for_exotel(b"\x11" * 3500, packet_bytes=3200)
    assert len(chunks) == 2
    assert len(chunks[0]) == 3200
    assert len(chunks[1]) == 320
    assert all(len(c) % EXOTEL_ALIGNMENT_BYTES == 0 for c in chunks)

    with pytest.raises(ValueError):
        chunk_pcm_for_exotel(b"\x11" * 320, packet_bytes=300)


def test_pcm16_to_wav_bytes_produces_valid_wav_header() -> None:
    wav = pcm16_to_wav_bytes(b"\x00" * 640, sample_rate=8000)
    assert wav.startswith(b"RIFF")
    assert b"WAVE" in wav[:16]


def test_exotel_websocket_connected_start_media_mark_stop() -> None:
    fake_handler = _FakeExotelVoiceHandler()
    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(fake_handler)
    try:
        client = TestClient(app)
        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "stream-1",
                        "start": {"call_sid": "call-123"},
                    }
                )
            )
            greeting_msg = json.loads(ws.receive_text())
            assert greeting_msg["event"] == "media"
            assert greeting_msg["stream_sid"] == "stream-1"
            greeting_bytes = base64.b64decode(greeting_msg["media"]["payload"])
            assert len(greeting_bytes) == 640

            inbound_b64 = base64.b64encode(b"\x05" * 1600).decode("ascii")
            ws.send_text(
                json.dumps({"event": "media", "media": {"payload": inbound_b64}})
            )
            ws.send_text(json.dumps({"event": "mark"}))

            p1 = json.loads(ws.receive_text())
            p2 = json.loads(ws.receive_text())
            assert len(base64.b64decode(p1["media"]["payload"])) == 3200
            assert len(base64.b64decode(p2["media"]["payload"])) == 320

            ws.send_text(json.dumps({"event": "stop"}))

        assert fake_handler.received_sessions == [("call-123", 1600)]
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())
