"""Tests for VOICE-02 VoiceAdapter, MockVoiceAdapter, and VoiceSessionCoordinator."""

import pytest

from app.voice.adapter import (
    MockVoiceAdapter,
    SarvamVoiceAdapter,
    VoiceConfigError,
)
from app.voice.session import VoiceSessionCoordinator


def test_voice_booking_end_to_end_with_mock_adapter() -> None:
    adapter = MockVoiceAdapter()
    coordinator = VoiceSessionCoordinator(voice_adapter=adapter)

    t1 = coordinator.handle_audio_turn(
        session_id="voice-1",
        audio_bytes=b"Book appointment on 2026-12-10 at 10:00 AM. My name is Asha Sharma, 9876543210",
    )
    assert t1.pending_confirmation is True
    assert t1.audio_bytes.startswith(b"MOCK_TTS[en-IN]:")

    t2 = coordinator.handle_audio_turn(session_id="voice-1", audio_bytes=b"yes")
    assert t2.pending_confirmation is False
    assert "confirmed" in t2.reply_text.lower()
    assert adapter.transcribe_calls == 2
    assert adapter.synthesize_calls == 2


def test_voice_silence_and_unclear_speech_escalate_after_retries() -> None:
    coordinator = VoiceSessionCoordinator(
        voice_adapter=MockVoiceAdapter(), max_audio_retries=1
    )

    r1 = coordinator.handle_audio_turn(session_id="voice-2", audio_bytes=b"__SILENCE__")
    assert r1.escalated is False
    assert "repeat" in r1.reply_text.lower()

    r2 = coordinator.handle_audio_turn(session_id="voice-2", audio_bytes=b"__UNCLEAR__")
    assert r2.escalated is True
    assert "clinic staff" in r2.reply_text.lower()


def test_voice_timeout_fails_safely_and_escalates() -> None:
    coordinator = VoiceSessionCoordinator(voice_adapter=MockVoiceAdapter())
    res = coordinator.handle_audio_turn(session_id="voice-3", audio_bytes=b"__TIMEOUT__")
    assert res.escalated is True
    assert "taking too long" in res.reply_text.lower()


def test_voice_interruption_cancels_pending_booking_cleanly() -> None:
    coordinator = VoiceSessionCoordinator(voice_adapter=MockVoiceAdapter())

    t1 = coordinator.handle_audio_turn(
        session_id="voice-4",
        audio_bytes=b"Book appointment on 2026-12-10 at 10:00 AM. My name is Ravi Kumar, 9876543211",
    )
    assert t1.pending_confirmation is True

    t2 = coordinator.handle_audio_turn(session_id="voice-4", audio_bytes=b"no")
    assert t2.pending_confirmation is False
    assert "not made any changes" in t2.reply_text.lower()


def test_sarvam_adapter_requires_api_key_without_leaking_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(VoiceConfigError) as exc_info:
        SarvamVoiceAdapter()
    assert "SARVAM_API_KEY" in str(exc_info.value)
