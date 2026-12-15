"""Live Sarvam + LangGraph + FastAPI voice pipeline factory (VOICE-03)."""

from __future__ import annotations

import io
import os
import wave

from app.graph import ReceptionSessionRunner
from app.i18n import greeting_text as localized_greeting_text, normalize_language
from app.llm.adapter import OpenAICompatibleLLMExtractor
from app.tools.fastapi_tools import FastApiClinicBackend
from app.voice.adapter import SarvamVoiceAdapter
from app.voice.session import VoiceSessionCoordinator


def _wav_to_pcm16(wav_bytes: bytes) -> bytes:
    """Strip RIFF/WAV header so Exotel receives raw Linear PCM frames."""
    if not wav_bytes.startswith(b"RIFF"):
        return wav_bytes
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        return wf.readframes(wf.getnframes())


class LiveExotelVoiceBridge:
    """Connects FastAPI's /ws/exotel handler to Sarvam + LangGraph + FastAPI tools."""

    def __init__(
        self,
        coordinator: VoiceSessionCoordinator,
        greeting_pcm: bytes,
        greeting_text: str = (
            "Hello, thank you for calling CallDoc Clinic for Doctor Meera Nair. "
            "How may I assist you today?"
        ),
    ) -> None:
        self._coordinator = coordinator
        self._greeting_pcm = greeting_pcm
        self._greeting_text = greeting_text
        self._greeting_cache_by_lang: dict[str, tuple[bytes, str]] = {}
        if greeting_pcm:
            self._greeting_cache_by_lang["en-IN"] = (greeting_pcm, greeting_text)

    def get_greeting_pcm(self, language_code: str = "en-IN") -> bytes:
        return bytes(self.get_greeting_details(language_code=language_code)["pcm_bytes"])

    def get_greeting_details(self, language_code: str = "en-IN") -> dict:
        lang = normalize_language(language_code)
        if lang in self._greeting_cache_by_lang:
            pcm, text = self._greeting_cache_by_lang[lang]
            return {"pcm_bytes": pcm, "reply_text": text}
        text = self._greeting_text if lang == "en-IN" else localized_greeting_text(lang)
        wav = self._coordinator.voice_adapter.synthesize(text, language_code=lang)
        pcm = _wav_to_pcm16(wav.audio_bytes)
        if pcm:
            self._greeting_cache_by_lang[lang] = (pcm, text)
        return {"pcm_bytes": pcm, "reply_text": text}

    def handle_utterance_details(
        self,
        session_id: str,
        pcm_bytes: bytes,
        language_code: str = "unknown",
        sample_rate: int = 8000,
    ) -> dict:
        in_rate = 16000 if sample_rate >= 16000 else 8000
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(in_rate)
            wf.writeframes(pcm_bytes)

        out = self._coordinator.handle_audio_turn(
            session_id=session_id,
            audio_bytes=buf.getvalue(),
            language_code=language_code or "unknown",
        )
        return {
            "pcm_bytes": _wav_to_pcm16(out.audio_bytes) if out.audio_bytes else b"",
            "transcript": out.transcript,
            "reply_text": out.reply_text,
            "language": out.language,
            "pending_confirmation": out.pending_confirmation,
            "escalated": out.escalated,
            "booking_receipt": out.booking_receipt,
            "end_call": out.end_call,
        }

    def handle_utterance_pcm(
        self,
        session_id: str,
        pcm_bytes: bytes,
        language_code: str = "unknown",
    ) -> bytes:
        return self.handle_utterance_details(
            session_id, pcm_bytes, language_code=language_code
        )["pcm_bytes"]

    def handle_chat_turn(self, session_id: str, message: str) -> dict:
        """Process a text chat turn through the shared LangGraph receptionist."""
        turn = self._coordinator.runner.handle_turn(
            session_id=session_id,
            user_text=message,
            channel="web",
            language="en-IN",
        )
        return {
            "session_id": turn.session_id,
            "reply_text": turn.reply_text,
            "pending_confirmation": turn.pending_confirmation,
            "escalated": turn.escalated,
            "intent": turn.intent,
            "booking_receipt": turn.booking_receipt,
            "end_call": turn.end_call,
        }


def build_live_exotel_voice_bridge(
    greeting_text: str = (
        "Hello, thank you for calling CallDoc Clinic for Doctor Meera Nair. "
        "How may I assist you today?"
    ),
) -> LiveExotelVoiceBridge:
    """Construct the full Sarvam + LangGraph + FastAPI bridge from environment config."""
    voice_adapter = SarvamVoiceAdapter()
    backend = FastApiClinicBackend(
        base_url=os.getenv("CALLDOC_API_BASE_URL", "http://127.0.0.1:8000"),
        clinic_id=os.environ["CALLDOC_CLINIC_ID"],
        doctor_id=os.environ["CALLDOC_DOCTOR_ID"],
        agent_token=os.environ["CALLDOC_AGENT_TOKEN"],
    )
    runner = ReceptionSessionRunner(
        backend=backend,  # type: ignore[arg-type]
        extractor=OpenAICompatibleLLMExtractor(),
    )
    coordinator = VoiceSessionCoordinator(voice_adapter=voice_adapter, runner=runner)
    greeting_pcm = b""
    try:
        greeting_wav = voice_adapter.synthesize(greeting_text, language_code="en-IN")
        greeting_pcm = _wav_to_pcm16(greeting_wav.audio_bytes)
    except Exception:  # noqa: BLE001
        greeting_pcm = b""
    return LiveExotelVoiceBridge(
        coordinator=coordinator,
        greeting_pcm=greeting_pcm,
        greeting_text=greeting_text,
    )
