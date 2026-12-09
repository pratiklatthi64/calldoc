"""Live Sarvam + LangGraph + FastAPI voice pipeline factory (VOICE-03)."""

from __future__ import annotations

import io
import os
import wave

from app.graph import ReceptionSessionRunner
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

    def __init__(self, coordinator: VoiceSessionCoordinator, greeting_pcm: bytes) -> None:
        self._coordinator = coordinator
        self._greeting_pcm = greeting_pcm

    def get_greeting_pcm(self) -> bytes:
        return self._greeting_pcm

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(8000)
            wf.writeframes(pcm_bytes)

        out = self._coordinator.handle_audio_turn(
            session_id=session_id,
            audio_bytes=buf.getvalue(),
            language_code="en-IN",
        )
        return _wav_to_pcm16(out.audio_bytes) if out.audio_bytes else b""


def build_live_exotel_voice_bridge(
    greeting_text: str = (
        "Hello! You have reached CallDoc's automated AI clinic receptionist. "
        "How may I help you today?"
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
    greeting_wav = voice_adapter.synthesize(greeting_text, language_code="en-IN")
    return LiveExotelVoiceBridge(
        coordinator=coordinator,
        greeting_pcm=_wav_to_pcm16(greeting_wav.audio_bytes),
    )
