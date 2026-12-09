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
    HttpExotelVoiceHandler,
    UtteranceEndpointDetector,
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


def test_utterance_endpoint_detector_ignores_silence_and_flushes_on_pause() -> None:
    detector = UtteranceEndpointDetector()
    silent_chunk = b"\x00" * 3200
    speech_chunk = b"\x05\x05" * 1600  # 3200 bytes of int16=1285 (> threshold)

    # Leading silence alone must never trigger an utterance flush
    for _ in range(10):
        assert detector.feed(silent_chunk) is None

    # Active speech accumulates across multiple seconds without chopping mid-sentence
    for _ in range(8):
        assert detector.feed(speech_chunk) is None

    # Trailing silence (4 * 3200 = 12800 bytes >= 700ms @ 8kHz) triggers flush
    flushed = None
    for _ in range(4):
        res = detector.feed(silent_chunk)
        if res is not None:
            flushed = res
            break

    assert flushed is not None
    assert len(flushed) >= len(speech_chunk) * 8


def test_exotel_websocket_ignores_pure_silence_and_auto_flushes_on_pause() -> None:
    fake_handler = _FakeExotelVoiceHandler()
    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(fake_handler)
    try:
        client = TestClient(app)
        silent_b64 = base64.b64encode(b"\x00" * 3200).decode("ascii")
        speech_b64 = base64.b64encode(b"\x05\x05" * 1600).decode("ascii")

        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "stream-2",
                        "start": {"call_sid": "call-vad-1"},
                    }
                )
            )
            ws.receive_text()  # greeting

            # Send 10 frames (2s) of pure silence -> handler must NOT be triggered
            for _ in range(10):
                ws.send_text(
                    json.dumps({"event": "media", "media": {"payload": silent_b64}})
                )
            assert fake_handler.received_sessions == []

            # Send 2 frames of speech followed by 4 frames of silence -> auto-flushes
            for _ in range(2):
                ws.send_text(
                    json.dumps({"event": "media", "media": {"payload": speech_b64}})
                )
            for _ in range(4):
                ws.send_text(
                    json.dumps({"event": "media", "media": {"payload": silent_b64}})
                )

            p1 = json.loads(ws.receive_text())
            p2 = json.loads(ws.receive_text())
            assert p1["event"] == "media"
            assert p2["event"] == "media"

            ws.send_text(json.dumps({"event": "stop"}))

        assert len(fake_handler.received_sessions) == 1
        assert fake_handler.received_sessions[0][0] == "call-vad-1"
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())


def test_http_exotel_voice_handler_and_create_app_wiring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    from app.config import get_settings
    from app.main import create_app

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/voice/greeting":
            return httpx.Response(
                200,
                json={"pcm_b64": base64.b64encode(b"\x07" * 640).decode("ascii")},
            )
        if request.url.path == "/voice/turn":
            body = json.loads(request.content.decode("utf-8"))
            assert body["session_id"] == "call-http-1"
            assert base64.b64decode(body["pcm_b64"]) == b"\x09" * 1600
            return httpx.Response(
                200,
                json={"pcm_b64": base64.b64encode(b"\x08" * 320).decode("ascii")},
            )
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(_mock_transport))
    http_handler = HttpExotelVoiceHandler("http://bridge.local", client=mock_client)
    assert http_handler.get_greeting_pcm() == b"\x07" * 640
    assert http_handler.handle_utterance_pcm("call-http-1", b"\x09" * 1600) == b"\x08" * 320

    prev = get_exotel_voice_handler()
    monkeypatch.setenv("VOICE_BRIDGE_URL", "http://127.0.0.1:8001")
    get_settings.cache_clear()
    try:
        create_app()
        configured = get_exotel_voice_handler()
        assert isinstance(configured, HttpExotelVoiceHandler)
        assert configured.bridge_url == "http://127.0.0.1:8001"
    finally:
        monkeypatch.delenv("VOICE_BRIDGE_URL", raising=False)
        get_settings.cache_clear()
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())
