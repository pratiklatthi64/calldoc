"""Exotel Voicebot Applet WebSocket audio chunker & voice turn handler (VOICE-03)."""

from __future__ import annotations

import array
import base64
import io
import logging
import math
import sys
import wave
from typing import Protocol

import httpx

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


def pcm16_rms(pcm_bytes: bytes) -> int:
    """Compute RMS amplitude for 16-bit signed little-endian mono PCM frames."""
    even_len = len(pcm_bytes) & ~1
    if even_len == 0:
        return 0
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:even_len])
    if sys.byteorder != "little":
        samples.byteswap()
    mean_sq = sum(s * s for s in samples) / len(samples)
    return int(math.sqrt(mean_sq))


class UtteranceEndpointDetector:
    """Energy-based speech/silence endpoint detector for 8 kHz 16-bit mono PCM."""

    def __init__(
        self,
        *,
        speech_rms_threshold: int = 350,
        min_speech_bytes: int = 1600,      # 100 ms @ 8 kHz
        silence_flush_bytes: int = 11200,  # 700 ms trailing pause
        max_utterance_bytes: int = 160000, # 10 s safety cap
        preroll_bytes: int = 3200,         # 200 ms leading context
    ) -> None:
        self.speech_rms_threshold = speech_rms_threshold
        self.min_speech_bytes = min_speech_bytes
        self.silence_flush_bytes = silence_flush_bytes
        self.max_utterance_bytes = max_utterance_bytes
        self.preroll_bytes = preroll_bytes

        self._preroll = bytearray()
        self._buffer = bytearray()
        self._has_speech = False
        self._silence_bytes = 0

    def _reset(self) -> None:
        self._preroll.clear()
        self._buffer.clear()
        self._has_speech = False
        self._silence_bytes = 0

    def feed(self, chunk: bytes) -> bytes | None:
        """Ingest one inbound PCM chunk and return a complete utterance if ended."""
        if not chunk:
            return None
        rms = pcm16_rms(chunk)

        if not self._has_speech:
            if rms >= self.speech_rms_threshold:
                self._has_speech = True
                if self._preroll:
                    self._buffer.extend(self._preroll)
                    self._preroll.clear()
                self._buffer.extend(chunk)
                self._silence_bytes = 0
            else:
                self._preroll.extend(chunk)
                if len(self._preroll) > self.preroll_bytes:
                    del self._preroll[: len(self._preroll) - self.preroll_bytes]
            return None

        self._buffer.extend(chunk)
        if rms < self.speech_rms_threshold:
            self._silence_bytes += len(chunk)
        else:
            self._silence_bytes = 0

        should_flush = (
            self._silence_bytes >= self.silence_flush_bytes
            and len(self._buffer) >= self.min_speech_bytes
        ) or len(self._buffer) >= self.max_utterance_bytes
        if should_flush:
            utterance = bytes(self._buffer)
            self._reset()
            return utterance
        return None

    def flush_pending(self) -> bytes | None:
        """Flush buffered speech when Exotel sends a stop event."""
        if not self._has_speech or len(self._buffer) < self.min_speech_bytes:
            self._reset()
            return None
        utterance = bytes(self._buffer)
        self._reset()
        return utterance

    def flush_on_mark(self) -> bytes | None:
        """Flush any buffered audio (speech or preroll) on an explicit mark checkpoint."""
        utterance = bytes(self._buffer) if self._buffer else bytes(self._preroll)
        self._reset()
        return utterance or None


class HttpExotelVoiceHandler:
    """ExotelVoiceHandler forwarding audio turns to the agentic-ai HTTP bridge."""

    def __init__(
        self,
        bridge_url: str,
        *,
        timeout_sec: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.bridge_url = bridge_url.rstrip("/")
        self._client = client or httpx.Client(trust_env=False, timeout=timeout_sec)
        self._greeting_cache: bytes | None = None

    def get_greeting_pcm(self) -> bytes:
        if self._greeting_cache is not None:
            return self._greeting_cache
        try:
            resp = self._client.get(f"{self.bridge_url}/voice/greeting")
            resp.raise_for_status()
            pcm = base64.b64decode(resp.json().get("pcm_b64", ""))
            if pcm:
                self._greeting_cache = pcm
            return pcm
        except Exception as exc:
            logger.warning("Failed to fetch Exotel greeting from bridge: %s", exc)
            return b""

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes:
        if not pcm_bytes:
            return b""
        try:
            resp = self._client.post(
                f"{self.bridge_url}/voice/turn",
                json={
                    "session_id": session_id,
                    "pcm_b64": base64.b64encode(pcm_bytes).decode("ascii"),
                },
            )
            resp.raise_for_status()
            return base64.b64decode(resp.json().get("pcm_b64", ""))
        except Exception as exc:
            logger.warning(
                "Voice bridge turn failed for session=%s: %s", session_id, exc
            )
            return b""
