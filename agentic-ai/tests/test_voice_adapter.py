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


def test_sarvam_adapter_synthesize_requests_8khz_telephony_audio() -> None:
    import base64
    from types import SimpleNamespace

    captured_kwargs: list[dict] = []

    class _FakeTTS:
        def convert(self, **kwargs):
            captured_kwargs.append(kwargs)
            return SimpleNamespace(
                audios=[base64.b64encode(b"RIFF\x00\x00\x00\x00WAVE").decode("ascii")]
            )

    fake_client = SimpleNamespace(text_to_speech=_FakeTTS())
    adapter = SarvamVoiceAdapter(api_key="test-key", client=fake_client)
    res = adapter.synthesize("Hello caller", language_code="en-IN")

    assert res.audio_bytes.startswith(b"RIFF")
    assert captured_kwargs[0]["model"] == "bulbul:v4-flash"
    assert captured_kwargs[0]["speech_sample_rate"] == 8000
    assert captured_kwargs[0]["language_code"] == "en-IN"


def test_sarvam_adapter_warm_persona_pace_and_auto_language_fallback() -> None:
    import base64
    from types import SimpleNamespace

    tts_calls: list[dict] = []

    class _FakeSTT:
        def transcribe(self, **kwargs):
            return SimpleNamespace(transcript="Namaste", language_code=None)

    class _FakeTTS:
        def convert(self, **kwargs):
            tts_calls.append(kwargs)
            return SimpleNamespace(
                audios=[base64.b64encode(b"RIFF\x00\x00\x00\x00WAVE").decode("ascii")]
            )

    fake_client = SimpleNamespace(speech_to_text=_FakeSTT(), text_to_speech=_FakeTTS())
    adapter = SarvamVoiceAdapter(api_key="test-key", client=fake_client)

    stt = adapter.transcribe(b"audio", language_code="unknown")
    assert stt.language_code == "en-IN"

    adapter.synthesize("Hello there", language_code="en-IN")
    adapter.synthesize("नमस्ते", language_code="hi-IN")
    adapter.synthesize("नमस्कार", language_code="mr-IN")
    adapter.synthesize("ನಮಸ್ಕಾರ", language_code="kn-IN")
    assert tts_calls[0]["speaker"] == "aparna_en_companion"
    assert tts_calls[0]["pace"] == 1.1
    assert tts_calls[1]["speaker"] == "aparna_hi_customer"
    assert tts_calls[2]["speaker"] == "ishita_mr_conversational"
    assert tts_calls[3]["speaker"] == "chaitra_kn_conversation"

    coord = VoiceSessionCoordinator(voice_adapter=MockVoiceAdapter())
    silence_out = coord.handle_audio_turn(
        session_id="auto-silence-1", audio_bytes=b"__SILENCE__", language_code="unknown"
    )
    assert silence_out.audio_bytes.startswith(b"MOCK_TTS[en-IN]:")
