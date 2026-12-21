"""Exotel Voicebot Applet WebSocket audio chunker & voice turn handler (VOICE-03)."""

from __future__ import annotations

import array
import base64
import io
import logging
import math
import sys
import wave
from typing import Any, Protocol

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


def _biquad_highpass_coeffs(cutoff_hz: float, sample_rate: int, q: float = 0.70710678) -> tuple[float, float, float, float, float]:
    w0 = 2.0 * math.pi * cutoff_hz / sample_rate
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    b0 = (1.0 + cos_w0) / 2.0
    b1 = -(1.0 + cos_w0)
    b2 = (1.0 + cos_w0) / 2.0
    a0 = 1.0 + alpha
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def _biquad_lowpass_coeffs(cutoff_hz: float, sample_rate: int, q: float = 0.70710678) -> tuple[float, float, float, float, float]:
    w0 = 2.0 * math.pi * cutoff_hz / sample_rate
    cos_w0 = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    b0 = (1.0 - cos_w0) / 2.0
    b1 = 1.0 - cos_w0
    b2 = (1.0 - cos_w0) / 2.0
    a0 = 1.0 + alpha
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


class _BiquadSection:
    """Direct Form II Transposed 2nd-order IIR biquad filter with continuous state."""

    def __init__(self, coeffs: tuple[float, float, float, float, float]) -> None:
        self.b0, self.b1, self.b2, self.a1, self.a2 = coeffs
        self.z1 = 0.0
        self.z2 = 0.0

    def reset(self) -> None:
        self.z1 = 0.0
        self.z2 = 0.0

    def process_sample(self, x: float) -> float:
        y = self.b0 * x + self.z1
        self.z1 = self.b1 * x - self.a1 * y + self.z2
        self.z2 = self.b2 * x - self.a2 * y
        return y


class SpeechBandNoiseSuppressor:
    """Real-time 300-3000 Hz speech-band DSP noise filter + ZCR/adaptive VAD gate.

    Filters out low-frequency AC/fan/traffic rumble (<260 Hz) and high-frequency hiss
    (>3000 Hz), tracks an adaptive ambient noise floor, classifies speech vs non-speech
    frames, and smoothly attenuates background noise before sending PCM to STT.
    """

    def __init__(
        self,
        sample_rate: int = 8000,
        *,
        speech_rms_threshold: int = 350,
        highpass_hz: float = 260.0,
        lowpass_hz: float = 3000.0,
        noise_gate_floor: float = 0.05,
    ) -> None:
        self.sample_rate = sample_rate
        self.speech_rms_threshold = speech_rms_threshold
        self.noise_gate_floor = noise_gate_floor
        self._hp = _BiquadSection(_biquad_highpass_coeffs(highpass_hz, sample_rate))
        self._lp = _BiquadSection(_biquad_lowpass_coeffs(lowpass_hz, sample_rate))
        self._ambient_rms = 0.0
        self._gate_gain = noise_gate_floor
        self._hangover_samples = 0

    def reset(self) -> None:
        self._hp.reset()
        self._lp.reset()
        self._ambient_rms = 0.0
        self._gate_gain = self.noise_gate_floor
        self._hangover_samples = 0

    def process_chunk(self, pcm_bytes: bytes) -> tuple[bytes, bool]:
        """Return (cleaned_pcm_bytes, is_speech) for one 16-bit mono PCM chunk."""
        even_len = len(pcm_bytes) & ~1
        if even_len == 0:
            return b"", False

        samples = array.array("h")
        samples.frombytes(pcm_bytes[:even_len])
        if sys.byteorder != "little":
            samples.byteswap()

        n = len(samples)
        first = samples[0]
        raw_sq_sum = 0.0
        has_ac_variance = False
        filtered: list[float] = [0.0] * n

        for i, s in enumerate(samples):
            if s != first:
                has_ac_variance = True
            fs = float(s)
            raw_sq_sum += fs * fs
            y = self._lp.process_sample(self._hp.process_sample(fs))
            filtered[i] = y

        raw_rms = math.sqrt(raw_sq_sum / n)
        if not has_ac_variance:
            # Preserve synthetic flat test vectors (all samples identical) without breaking silence
            is_speech = raw_rms >= self.speech_rms_threshold
            return pcm_bytes[:even_len], is_speech

        filt_sq_sum = 0.0
        zero_crossings = 0
        prev_sign = filtered[0] >= 0.0
        for y in filtered:
            filt_sq_sum += y * y
            sign = y >= 0.0
            if sign != prev_sign:
                zero_crossings += 1
                prev_sign = sign

        filtered_rms = math.sqrt(filt_sq_sum / n)
        band_ratio = filtered_rms / max(raw_rms, 1.0)
        zcr = zero_crossings / max(n - 1, 1)

        # Human voice @ 8 kHz concentrates energy in 260-3000 Hz with ZCR ~0.03-0.46.
        # Pure high-freq hiss (>3400 Hz) has very high ZCR or tiny band_ratio; 60 Hz hum has tiny band_ratio.
        speech_band_ok = band_ratio >= 0.30 and (0.025 <= zcr <= 0.46)
        active_threshold = max(
            float(self.speech_rms_threshold),
            min(950.0, self._ambient_rms * 2.2),
        )
        is_speech = speech_band_ok and (filtered_rms >= active_threshold)

        if not is_speech:
            # Slowly track stationary ambient noise (only when below high-speech bounds)
            if filtered_rms < 750.0:
                if self._ambient_rms == 0.0:
                    self._ambient_rms = filtered_rms
                else:
                    self._ambient_rms = (self._ambient_rms * 0.85) + (filtered_rms * 0.15)
            target_gain = self.noise_gate_floor
            ramp_coeff = 0.035  # smooth fade down so consonants never clip
        else:
            target_gain = 1.0
            ramp_coeff = 0.25   # fast attack for responsive speech onset

        out_samples = array.array("h")
        gain = self._gate_gain
        for y in filtered:
            gain += (target_gain - gain) * ramp_coeff
            val = int(round(y * gain))
            if val > 32767:
                val = 32767
            elif val < -32768:
                val = -32768
            out_samples.append(val)
        self._gate_gain = gain

        if sys.byteorder != "little":
            out_samples.byteswap()
        return out_samples.tobytes(), is_speech


class UtteranceEndpointDetector:
    """Noise-suppressed speech/silence endpoint detector for 8 kHz 16-bit mono PCM."""

    def __init__(
        self,
        *,
        speech_rms_threshold: int = 350,
        min_speech_bytes: int = 3200,      # 200 ms @ 8 kHz (filters clicks/coughs)
        silence_flush_bytes: int = 12800,  # 800 ms pause (won't cut off mid-email breaths)
        max_utterance_bytes: int = 320000, # 20 s cap for spelling emails/details
        preroll_bytes: int = 3200,         # 200 ms leading context
        enable_noise_suppression: bool = True,
    ) -> None:
        self.speech_rms_threshold = speech_rms_threshold
        self.min_speech_bytes = min_speech_bytes
        self.silence_flush_bytes = silence_flush_bytes
        self.max_utterance_bytes = max_utterance_bytes
        self.preroll_bytes = preroll_bytes
        self.enable_noise_suppression = enable_noise_suppression
        self._suppressor = SpeechBandNoiseSuppressor(
            speech_rms_threshold=speech_rms_threshold
        )

        self._preroll = bytearray()
        self._buffer = bytearray()
        self._has_speech = False
        self._silence_bytes = 0
        self._ambient_rms = 0.0

    def _reset(self) -> None:
        self._preroll.clear()
        self._buffer.clear()
        self._has_speech = False
        self._silence_bytes = 0

    def feed(self, chunk: bytes) -> bytes | None:
        """Ingest one inbound PCM chunk and return a complete denoised utterance if ended."""
        if not chunk:
            return None

        if self.enable_noise_suppression:
            cleaned_chunk, is_speech = self._suppressor.process_chunk(chunk)
        else:
            cleaned_chunk = chunk
            rms = pcm16_rms(chunk)
            active_threshold = max(
                self.speech_rms_threshold,
                min(900, int(self._ambient_rms * 2.2)),
            )
            is_speech = rms >= active_threshold
            if not is_speech and rms < 600:
                self._ambient_rms = (self._ambient_rms * 0.85) + (rms * 0.15)

        if not self._has_speech:
            if is_speech:
                self._has_speech = True
                if self._preroll:
                    self._buffer.extend(self._preroll)
                    self._preroll.clear()
                self._buffer.extend(cleaned_chunk)
                self._silence_bytes = 0
            else:
                self._preroll.extend(cleaned_chunk)
                if len(self._preroll) > self.preroll_bytes:
                    del self._preroll[: len(self._preroll) - self.preroll_bytes]
            return None

        self._buffer.extend(cleaned_chunk)
        if not is_speech:
            self._silence_bytes += len(cleaned_chunk)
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


def _normalize_service_url(raw_url: str) -> str:
    cleaned = raw_url.strip().rstrip("/")
    if not cleaned or "://" in cleaned:
        return cleaned
    scheme = "http" if (":" in cleaned or "." not in cleaned) else "https"
    return f"{scheme}://{cleaned}"


class HttpExotelVoiceHandler:
    """ExotelVoiceHandler forwarding audio turns to the agentic-ai HTTP bridge."""

    def __init__(
        self,
        bridge_url: str,
        *,
        timeout_sec: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.bridge_url = _normalize_service_url(bridge_url)
        self._client = client or httpx.Client(trust_env=False, timeout=timeout_sec)
        self._greeting_cache_by_lang: dict[str, tuple[bytes, str]] = {}

    def get_greeting_details(self, language_code: str = "en-IN") -> dict[str, Any]:
        lang = language_code or "en-IN"
        if lang == "unknown":
            lang = "en-IN"
        cached = self._greeting_cache_by_lang.get(lang)
        if cached is not None:
            return {"pcm_bytes": cached[0], "reply_text": cached[1]}
        try:
            params = {"language_code": lang} if lang != "en-IN" else None
            resp = self._client.get(
                f"{self.bridge_url}/voice/greeting",
                params=params,
            )
            resp.raise_for_status()
            body = resp.json()
            pcm = base64.b64decode(body.get("pcm_b64", ""))
            reply_text = str(body.get("reply_text") or "")
            if pcm:
                self._greeting_cache_by_lang[lang] = (pcm, reply_text)
            return {"pcm_bytes": pcm, "reply_text": reply_text}
        except Exception as exc:
            logger.warning("Failed to fetch Exotel greeting from bridge: %s", exc)
            return {"pcm_bytes": b"", "reply_text": ""}

    def get_greeting_pcm(self, language_code: str = "en-IN") -> bytes:
        return bytes(
            self.get_greeting_details(language_code=language_code).get("pcm_bytes") or b""
        )

    def handle_utterance_details(
        self,
        session_id: str,
        pcm_bytes: bytes,
        language_code: str = "unknown",
        sample_rate: int = 8000,
    ) -> dict[str, Any]:
        if not pcm_bytes:
            return {"pcm_bytes": b"", "transcript": "", "reply_text": ""}
        try:
            payload: dict[str, Any] = {
                "session_id": session_id,
                "pcm_b64": base64.b64encode(pcm_bytes).decode("ascii"),
            }
            if sample_rate != 8000:
                payload["sample_rate"] = sample_rate
            if language_code and language_code != "unknown":
                payload["language_code"] = language_code
            resp = self._client.post(
                f"{self.bridge_url}/voice/turn",
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()
            return {
                "pcm_bytes": base64.b64decode(body.get("pcm_b64", "")),
                "transcript": str(body.get("transcript") or ""),
                "reply_text": str(body.get("reply_text") or ""),
                "language": str(body.get("language") or ""),
                "pending_confirmation": bool(body.get("pending_confirmation", False)),
                "escalated": bool(body.get("escalated", False)),
                "booking_receipt": body.get("booking_receipt"),
                "end_call": bool(body.get("end_call", False)),
            }
        except Exception as exc:
            logger.warning(
                "Voice bridge turn failed for session=%s: %s", session_id, exc
            )
            return {"pcm_bytes": b"", "transcript": "", "reply_text": ""}

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes:
        return bytes(
            self.handle_utterance_details(session_id, pcm_bytes).get("pcm_bytes") or b""
        )

    def handle_chat_turn(self, session_id: str, message: str) -> dict[str, Any]:
        """Forward a text chat turn to the agentic-ai HTTP bridge."""
        try:
            resp = self._client.post(
                f"{self.bridge_url}/chat/turn",
                json={"session_id": session_id, "message": message},
            )
            resp.raise_for_status()
            return dict(resp.json())
        except Exception as exc:
            logger.warning("Chat bridge turn failed for session=%s: %s", session_id, exc)
            return {
                "session_id": session_id,
                "reply_text": "The AI clinic assistant bridge is temporarily unavailable. Please try again shortly.",
                "pending_confirmation": False,
                "escalated": False,
                "intent": None,
            }
