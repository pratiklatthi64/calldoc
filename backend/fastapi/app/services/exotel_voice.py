"""Exotel Voicebot Applet WebSocket audio chunker & voice turn handler (VOICE-03)."""

from __future__ import annotations

import io
import logging
import wave
from typing import Protocol

logger = logging.getLogger("calldoc.exotel")

EXOTEL_ALIGNMENT_BYTES = 320
EXOTEL_DEFAULT_PACKET_BYTES = 3200  # 100 ms @ 16kHz 16-bit mono PCM (>= 3.2 KB)
EXOTEL_MAX_PACKET_BYTES = 96000     # <= 100 KB limit

WELCOME_GREETING_TEXT = (
    "Hello! You have reached CallDoc's automated AI clinic receptionist. "
    "I can help you check doctor availability, book, reschedule, or cancel an appointment. "
    "How may I help you today?"
)


def chunk_pcm_for_exotel(
    raw_pcm: bytes, packet_bytes: int = EXOTEL_DEFAULT_PACKET_BYTES
) -> list[bytes]:
    """Split raw PCM bytes into Exotel-compliant 320-byte-aligned packets."""
    if not raw_pcm:
        return []
    if packet_bytes < EXOTEL_ALIGNMENT_BYTES or packet_bytes % EXOTEL_ALIGNMENT_BYTES != 0:
        raise ValueError("packet_bytes must be a positive multiple of 320 bytes")
    if packet_bytes > EXOTEL_MAX_PACKET_BYTES:
        raise ValueError("packet_bytes must not exceed 96000 bytes")

    remainder = len(raw_pcm) % EXOTEL_ALIGNMENT_BYTES
    aligned = (
        raw_pcm
        if remainder == 0
        else raw_pcm + (b"\x00" * (EXOTEL_ALIGNMENT_BYTES - remainder))
    )
    return [aligned[i : i + packet_bytes] for i in range(0, len(aligned), packet_bytes)]


def pcm16_to_wav_bytes(
    pcm_bytes: bytes, sample_rate: int = 8000, channels: int = 1
) -> bytes:
    """Wrap raw 16-bit Linear PCM frames in a WAV container for STT APIs."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)  # 16-bit PCM
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return buf.getvalue()


class ExotelVoiceHandler(Protocol):
    """Protocol connecting Exotel WebSocket frames to the AI voice pipeline."""

    def get_greeting_pcm(self) -> bytes: ...

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes: ...


class FallbackExotelVoiceHandler:
    """Safe default handler when live Sarvam credentials are not configured yet."""

    def __init__(self, greeting_pcm: bytes | None = None) -> None:
        # 100 ms silent PCM frame when TTS is unconfigured (never crashes WebSocket)
        self._greeting_pcm = greeting_pcm if greeting_pcm is not None else b""

    def get_greeting_pcm(self) -> bytes:
        return self._greeting_pcm

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes:
        logger.info(
            "Exotel utterance received for session=%s (%d bytes); live voice pipeline unconfigured.",
            session_id,
            len(pcm_bytes),
        )
        return b""
