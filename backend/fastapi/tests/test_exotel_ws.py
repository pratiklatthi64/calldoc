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


def test_exotel_websocket_emits_transcripts_for_browser_session() -> None:
    def _mock_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/voice/greeting":
            return httpx.Response(
                200,
                json={
                    "pcm_b64": base64.b64encode(b"\x01" * 320).decode("ascii"),
                    "reply_text": "Hello from CallDoc",
                },
            )
        if request.url.path == "/voice/turn":
            return httpx.Response(
                200,
                json={
                    "pcm_b64": base64.b64encode(b"\x02" * 320).decode("ascii"),
                    "transcript": "Book tomorrow at 11 AM",
                    "reply_text": "On Friday, 11 December at 11:00 AM works.",
                    "pending_confirmation": True,
                    "escalated": False,
                },
            )
        return httpx.Response(404)

    import httpx

    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(
        HttpExotelVoiceHandler(
            "http://bridge.local",
            client=httpx.Client(transport=httpx.MockTransport(_mock_transport)),
        )
    )
    try:
        client = TestClient(app)
        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "web-stream-tx",
                        "start": {"call_sid": "web-call-tx", "emit_transcripts": True},
                    }
                )
            )
            m1 = json.loads(ws.receive_text())
            m2 = json.loads(ws.receive_text())
            events_start = [m1, m2]
            tx_start = [e for e in events_start if e["event"] == "transcript"]
            assert len(tx_start) == 1
            assert tx_start[0]["text"] == "Hello from CallDoc"

            ws.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "media": {"payload": base64.b64encode(b"\x05" * 1600).decode("ascii")},
                    }
                )
            )
            ws.send_text(json.dumps({"event": "mark"}))
            turn_msgs = [json.loads(ws.receive_text()) for _ in range(3)]
            tx_turn = [e for e in turn_msgs if e["event"] == "transcript"]
            assert [e["role"] for e in tx_turn] == ["user", "assistant"]
            assert tx_turn[0]["text"] == "Book tomorrow at 11 AM"
            assert tx_turn[1]["pending_confirmation"] is True
            ws.send_text(json.dumps({"event": "stop"}))
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())


def test_exotel_websocket_emits_booking_receipt_and_auto_ends_call() -> None:
    import httpx

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/voice/greeting":
            return httpx.Response(
                200,
                json={
                    "pcm_b64": base64.b64encode(b"\x01" * 320).decode("ascii"),
                    "reply_text": "Namaste! How can I help?",
                },
            )
        if request.url.path == "/voice/turn":
            return httpx.Response(
                200,
                json={
                    "pcm_b64": base64.b64encode(b"\x02" * 320).decode("ascii"),
                    "transcript": "Yes, book it and goodbye",
                    "reply_text": "Booked! Goodbye!",
                    "language": "mr-IN",
                    "booking_receipt": {
                        "appointment_id": "apt-receipt-99",
                        "patient_name": "Aarav Kulkarni",
                        "date": "2026-12-10",
                        "slot_time": "10:00 AM",
                        "status": "confirmed",
                    },
                    "end_call": True,
                },
            )
        return httpx.Response(404)

    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(
        HttpExotelVoiceHandler(
            "http://bridge.local",
            client=httpx.Client(transport=httpx.MockTransport(_mock_transport)),
        )
    )
    try:
        client = TestClient(app)
        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "web-stream-end",
                        "start": {"call_sid": "web-call-end", "emit_transcripts": True},
                    }
                )
            )
            _ = [json.loads(ws.receive_text()) for _ in range(2)]

            ws.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "media": {"payload": base64.b64encode(b"\x05" * 1600).decode("ascii")},
                    }
                )
            )
            ws.send_text(json.dumps({"event": "mark"}))
            events = [json.loads(ws.receive_text()) for _ in range(5)]
            event_types = [e["event"] for e in events]
            assert "booking_receipt" in event_types
            assert "call_ended" in event_types
            receipt_evt = next(e for e in events if e["event"] == "booking_receipt")
            assert receipt_evt["receipt"]["appointment_id"] == "apt-receipt-99"
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())


def test_detector_does_not_interrupt_on_short_breath_pause_mid_email() -> None:
    detector = UtteranceEndpointDetector()
    silent_chunk = b"\x00" * 3200   # 200 ms
    speech_chunk = b"\x05\x05" * 1600  # 200 ms

    # User starts saying email -> 600 ms breath pause -> finishes email -> 800 ms pause
    assert detector.feed(speech_chunk) is None
    assert detector.feed(speech_chunk) is None
    for _ in range(3):  # 600 ms pause must NOT prematurely interrupt!
        assert detector.feed(silent_chunk) is None
    assert detector.feed(speech_chunk) is None
    assert detector.feed(speech_chunk) is None

    flushed = None
    for _ in range(4):  # 800 ms true end-of-turn pause flushes complete sentence
        res = detector.feed(silent_chunk)
        if res is not None:
            flushed = res
            break
    assert flushed is not None
    assert len(flushed) >= len(speech_chunk) * 4 + len(silent_chunk) * 7


def test_browser_session_waits_for_long_pause_between_sentences() -> None:
    """Browser sessions (silence_flush_ms=2200) must keep 1.6s mid-reply pauses in one single utterance."""
    received: list[tuple[str, bytes]] = []

    class _RecordingHandler:
        def get_greeting_details(self, language_code: str = "en-IN"):
            return {"pcm_bytes": b"", "reply_text": "Hello"}

        def handle_utterance_details(self, session_id: str, pcm_bytes: bytes, language_code: str = "unknown"):
            received.append((session_id, pcm_bytes))
            return {"pcm_bytes": b"\x01" * 320, "transcript": "full", "reply_text": "Got all details."}

    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(_RecordingHandler())  # type: ignore[arg-type]
    try:
        client = TestClient(app)
        silent_b64 = base64.b64encode(b"\x00" * 3200).decode("ascii")  # 200 ms
        speech_b64 = base64.b64encode(b"\x05\x05" * 1600).decode("ascii")  # 200 ms

        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "web-stream-long",
                        "start": {
                            "call_sid": "web-call-long",
                            "emit_transcripts": True,
                            "silence_flush_ms": 2200,
                        },
                    }
                )
            )
            _ = json.loads(ws.receive_text())  # greeting transcript

            # Sentence 1 -> 1.6s pause (8 * 200ms) -> Sentence 2
            for _ in range(2):
                ws.send_text(json.dumps({"event": "media", "media": {"payload": speech_b64}}))
            for _ in range(8):
                ws.send_text(json.dumps({"event": "media", "media": {"payload": silent_b64}}))
            for _ in range(2):
                ws.send_text(json.dumps({"event": "media", "media": {"payload": speech_b64}}))

            # Must NOT have fired a split turn before 2.2s end-of-turn silence!
            assert received == []

            # Now true 2.2s end pause (11 * 200ms = 2200ms) flushes as ONE combined turn
            for _ in range(11):
                ws.send_text(json.dumps({"event": "media", "media": {"payload": silent_b64}}))

            _ = [json.loads(ws.receive_text()) for _ in range(3)]  # 2 transcripts + 1 media
            ws.send_text(json.dumps({"event": "stop"}))

        assert len(received) == 1
        assert len(received[0][1]) >= 3200 * 23
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())


def _synth_pcm16_sine(freq_hz: float, amplitude: int, num_samples: int, sample_rate: int = 8000) -> bytes:
    import math
    import struct

    return struct.pack(
        f"<{num_samples}h",
        *[
            max(-32768, min(32767, int(amplitude * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))))
            for i in range(num_samples)
        ],
    )


def test_noise_suppressor_rejects_low_freq_hum_and_high_freq_hiss_while_keeping_speech() -> None:
    from app.services.exotel_voice import SpeechBandNoiseSuppressor, pcm16_rms

    suppressor = SpeechBandNoiseSuppressor()
    # 60 Hz fan/AC hum at noticeable volume
    hum_chunk = _synth_pcm16_sine(60.0, amplitude=1800, num_samples=1600)
    # High-frequency mic hiss (3800 Hz near Nyquist)
    hiss_chunk = _synth_pcm16_sine(3800.0, amplitude=1600, num_samples=1600)
    # Human speech fundamental/formant band (550 Hz)
    speech_chunk = _synth_pcm16_sine(550.0, amplitude=2500, num_samples=1600)

    cleaned_hum, hum_is_speech = suppressor.process_chunk(hum_chunk)
    cleaned_hiss, hiss_is_speech = suppressor.process_chunk(hiss_chunk)
    cleaned_speech, speech_is_speech = suppressor.process_chunk(speech_chunk)

    assert hum_is_speech is False
    assert hiss_is_speech is False
    assert speech_is_speech is True
    assert pcm16_rms(cleaned_hum) < pcm16_rms(hum_chunk) * 0.25
    assert pcm16_rms(cleaned_hiss) < pcm16_rms(hiss_chunk) * 0.35
    assert pcm16_rms(cleaned_speech) >= pcm16_rms(speech_chunk) * 0.55


def test_detector_ignores_loud_fan_hum_and_flushes_real_speech_only() -> None:
    detector = UtteranceEndpointDetector(min_speech_bytes=3200, silence_flush_bytes=6400)
    hum_chunk = _synth_pcm16_sine(60.0, amplitude=1800, num_samples=1600)  # 200 ms
    speech_chunk = _synth_pcm16_sine(600.0, amplitude=2600, num_samples=1600)  # 200 ms

    # 1.2s of steady 60 Hz hum must NEVER start an utterance
    for _ in range(6):
        assert detector.feed(hum_chunk) is None

    # Real speech followed by trailing fan noise (not silence!) should still flush cleanly!
    for _ in range(3):
        assert detector.feed(speech_chunk) is None

    flushed = None
    for _ in range(4):
        res = detector.feed(hum_chunk)
        if res is not None:
            flushed = res
            break

    assert flushed is not None
    assert len(flushed) >= len(speech_chunk) * 3


def test_exotel_websocket_emits_thinking_status_before_reply() -> None:
    import httpx

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/voice/greeting":
            return httpx.Response(
                200,
                json={
                    "pcm_b64": base64.b64encode(b"\x01" * 320).decode("ascii"),
                    "reply_text": "Hello from CallDoc",
                },
            )
        if request.url.path == "/voice/turn":
            return httpx.Response(
                200,
                json={
                    "pcm_b64": base64.b64encode(b"\x02" * 320).decode("ascii"),
                    "transcript": "I need an appointment",
                    "reply_text": "Sure, which day works for you?",
                },
            )
        return httpx.Response(404)

    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(
        HttpExotelVoiceHandler(
            "http://bridge.local",
            client=httpx.Client(transport=httpx.MockTransport(_mock_transport)),
        )
    )
    try:
        client = TestClient(app)
        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "web-stream-status",
                        "start": {
                            "call_sid": "web-call-status",
                            "emit_transcripts": True,
                            "emit_status": True,
                        },
                    }
                )
            )
            # Greeting: transcript + media + listening status
            _ = [json.loads(ws.receive_text()) for _ in range(3)]

            ws.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "media": {"payload": base64.b64encode(b"\x05" * 1600).decode("ascii")},
                    }
                )
            )
            ws.send_text(json.dumps({"event": "mark"}))

            turn_events = [json.loads(ws.receive_text()) for _ in range(5)]
            assert turn_events[0]["event"] == "status"
            assert turn_events[0]["status"] == "thinking"
            assert any(e["event"] == "transcript" and e["role"] == "assistant" for e in turn_events)
            assert turn_events[-1]["event"] == "status"
            assert turn_events[-1]["status"] == "speaking"
            assert isinstance(turn_events[-1].get("latency_ms"), (int, float))

            ws.send_text(json.dumps({"event": "stop"}))
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())
