"""Provider-neutral VoiceAdapter, MockVoiceAdapter, and SarvamVoiceAdapter."""

import base64
import io
import os
import re
from typing import Any, Protocol

from pydantic import BaseModel

from app.observability import traceable_span


class VoiceAdapterError(RuntimeError):
    """Base error for voice transcription/synthesis failures."""


class VoiceSilenceError(VoiceAdapterError):
    """Raised when audio contains silence or no speech."""


class VoiceUnclearSpeechError(VoiceAdapterError):
    """Raised when speech cannot be transcribed clearly."""


class VoiceTimeoutError(VoiceAdapterError):
    """Raised when the voice provider times out."""


class VoiceConfigError(VoiceAdapterError):
    """Raised when required voice provider credentials are missing."""


class VoiceTranscription(BaseModel):
    transcript: str
    language_code: str = "en-IN"


class VoiceSynthesis(BaseModel):
    audio_bytes: bytes
    content_type: str = "audio/wav"


class VoiceAdapter(Protocol):
    """Provider-neutral STT + TTS interface."""

    @traceable_span("sarvam.stt.saaras_v4", run_type="tool", redact_bytes=True)
    def transcribe(
        self,
        audio_bytes: bytes,
        language_code: str = "en-IN",
        keyterms: list[str] | None = None,
    ) -> VoiceTranscription: ...

    @traceable_span("sarvam.tts.bulbul_v4", run_type="tool", redact_bytes=True)
    def synthesize(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: str | None = None,
    ) -> VoiceSynthesis: ...


class MockVoiceAdapter:
    """Deterministic mock voice adapter for VOICE-02 offline tests.

    Decodes UTF-8 test payloads unless special control markers are passed:
    - empty bytes or b"__SILENCE__" -> raises VoiceSilenceError
    - b"__UNCLEAR__" -> raises VoiceUnclearSpeechError
    - b"__TIMEOUT__" -> raises VoiceTimeoutError
    """

    def __init__(self) -> None:
        self.transcribe_calls: int = 0
        self.synthesize_calls: int = 0

    @traceable_span("sarvam.stt.saaras_v4", run_type="tool", redact_bytes=True)
    def transcribe(
        self,
        audio_bytes: bytes,
        language_code: str = "en-IN",
        keyterms: list[str] | None = None,
    ) -> VoiceTranscription:
        self.transcribe_calls += 1
        if not audio_bytes or audio_bytes == b"__SILENCE__":
            raise VoiceSilenceError("No speech detected in audio.")
        if audio_bytes == b"__UNCLEAR__":
            raise VoiceUnclearSpeechError("Speech was too noisy or unclear.")
        if audio_bytes == b"__TIMEOUT__":
            raise VoiceTimeoutError("Speech-to-text request timed out.")

        text = audio_bytes.decode("utf-8", errors="replace").strip()
        if not text:
            raise VoiceSilenceError("No speech detected in audio.")
        return VoiceTranscription(transcript=text, language_code=language_code)

    @traceable_span("sarvam.tts.bulbul_v4", run_type="tool", redact_bytes=True)
    def synthesize(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: str | None = None,
    ) -> VoiceSynthesis:
        self.synthesize_calls += 1
        return VoiceSynthesis(
            audio_bytes=f"MOCK_TTS[{language_code}]:{text}".encode("utf-8"),
            content_type="audio/wav",
        )


class SarvamVoiceAdapter:
    """Official Sarvam AI SDK adapter (saaras:v4 STT + bulbul:v4-flash TTS)."""

    _DEFAULT_SPEAKERS: dict[str, str] = {
        "en-IN": "aparna_en_companion",
        "hi-IN": "aparna_hi_customer",
        "mr-IN": "ishita_mr_conversational",
        "kn-IN": "chaitra_kn_conversation",
    }

    @staticmethod
    def _normalize_tts_language(language_code: str | None) -> str:
        if not language_code or language_code in ("unknown", "auto"):
            return "en-IN"
        return language_code

    def __init__(
        self,
        api_key: str | None = None,
        *,
        default_sample_rate: int = 8000,
        pace: float = 1.1,
        client: Any | None = None,
    ) -> None:
        self._default_sample_rate = default_sample_rate
        self._pace = pace
        if client is not None:
            self._client = client
            return
        resolved_key = api_key or os.getenv("SARVAM_API_KEY")
        if not resolved_key or "<your-" in resolved_key:
            raise VoiceConfigError(
                "SARVAM_API_KEY must be set in environment configuration"
            )
        from sarvamai import SarvamAI

        self._client = SarvamAI(api_subscription_key=resolved_key)

    @traceable_span("sarvam.stt.saaras_v4", run_type="tool", redact_bytes=True)
    def transcribe(
        self,
        audio_bytes: bytes,
        language_code: str = "en-IN",
        keyterms: list[str] | None = None,
    ) -> VoiceTranscription:
        if not audio_bytes:
            raise VoiceSilenceError("Audio payload is empty.")
        kwargs: dict = {
            "file": ("audio.wav", io.BytesIO(audio_bytes), "audio/wav"),
            "model": "saaras:v4",
            "mode": "transcribe",
            "language_code": language_code,
        }
        if keyterms:
            kwargs["keyterms"] = keyterms[:50]

        response = self._client.speech_to_text.transcribe(**kwargs)
        transcript = (getattr(response, "transcript", "") or "").strip()
        if not transcript:
            raise VoiceUnclearSpeechError("Empty transcript returned by Sarvam STT.")
        detected = getattr(response, "language_code", None) or self._normalize_tts_language(
            language_code
        )
        return VoiceTranscription(transcript=transcript, language_code=detected)

    @traceable_span("sarvam.tts.bulbul_v4", run_type="tool", redact_bytes=True)
    def synthesize(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: str | None = None,
        sample_rate: int | None = None,
    ) -> VoiceSynthesis:
        tts_lang = self._normalize_tts_language(language_code)
        chosen_speaker = speaker or self._DEFAULT_SPEAKERS.get(
            tts_lang, "aparna_en_companion"
        )
        chosen_rate = (
            sample_rate if sample_rate is not None else self._default_sample_rate
        )
        spoken_text = re.sub(r"\bDr\.\s*", "Doctor ", text)
        tts_client = self._client.text_to_speech
        convert_stream = getattr(tts_client, "convert_stream", None)
        if callable(convert_stream):
            chunks = convert_stream(
                text=spoken_text,
                language_code=tts_lang,
                model="bulbul:v4-flash",
                speaker=chosen_speaker,
                speech_sample_rate=chosen_rate,
                pace=self._pace,
                enable_preprocessing=True,
                enable_cached_responses=True,
                output_audio_codec="wav",
            )
            audio_bytes = b"".join(chunks)
            if audio_bytes:
                return VoiceSynthesis(audio_bytes=audio_bytes, content_type="audio/wav")

        response = tts_client.convert(
            text=spoken_text,
            language_code=tts_lang,
            model="bulbul:v4-flash",
            speaker=chosen_speaker,
            speech_sample_rate=chosen_rate,
            pace=self._pace,
            enable_preprocessing=True,
        )
        audios = getattr(response, "audios", None) or []
        if not audios:
            raise VoiceAdapterError("Sarvam TTS returned no audio data.")
        return VoiceSynthesis(
            audio_bytes=base64.b64decode(audios[0]),
            content_type="audio/wav",
        )
