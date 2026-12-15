"""Voice session coordinator linking VoiceAdapter to LangGraph ReceptionSessionRunner."""

import re
from typing import Any

from pydantic import BaseModel

from app.graph import ReceptionSessionRunner
from app.i18n import timeout_error_text, trouble_hearing_text, unclear_speech_text
from app.observability import record_session_metadata, traceable_span
from app.voice.adapter import (
    VoiceAdapter,
    VoiceAdapterError,
    VoiceSilenceError,
    VoiceTimeoutError,
    VoiceUnclearSpeechError,
)

_TRAILING_INCOMPLETE_TOKENS = {
    "at", "dot", "and", "आणि", "और",
}

_TRAILING_INCOMPLETE_PHRASES = (
    "hold on",
    "one second",
    "one moment",
    "at the rate",
    "एक मिनिट",
    "एक सेकंड",
)


def _looks_incomplete_utterance(text: str) -> bool:
    """Detect only explicit mid-email pauses or 'wait/hold on' so normal replies are never swallowed."""
    cleaned = re.sub(r"[,.!?।]+$", "", text.strip()).strip().lower()
    if not cleaned:
        return False
    if cleaned.endswith("@") or cleaned.endswith(" at") or cleaned.endswith(" dot"):
        return True
    if any(cleaned.endswith(phrase) for phrase in _TRAILING_INCOMPLETE_PHRASES):
        return True
    words = cleaned.split()
    if len(words) == 1 and words[0] in {"wait", "थांबा", "रुको"}:
        return True
    if len(words) >= 2 and words[-1] in _TRAILING_INCOMPLETE_TOKENS:
        return True
    return False


class VoiceTurnOutput(BaseModel):
    session_id: str
    transcript: str
    reply_text: str
    audio_bytes: bytes
    language: str = "en-IN"
    pending_confirmation: bool = False
    escalated: bool = False
    booking_receipt: dict[str, Any] | None = None
    end_call: bool = False


class VoiceSessionCoordinator:
    """Handles STT -> LangGraph -> TTS turns with silence, unclear, timeout, and retry guards."""

    def __init__(
        self,
        voice_adapter: VoiceAdapter,
        runner: ReceptionSessionRunner | None = None,
        max_audio_retries: int = 2,
    ) -> None:
        self.voice_adapter = voice_adapter
        self.runner = runner or ReceptionSessionRunner()
        self.max_audio_retries = max_audio_retries
        self._audio_failures_by_session: dict[str, int] = {}
        self._pending_transcript_by_session: dict[str, str] = {}

    @traceable_span("calldoc.voice.turn", run_type="chain", redact_bytes=True)
    def handle_audio_turn(
        self,
        session_id: str,
        audio_bytes: bytes,
        language_code: str = "en-IN",
    ) -> VoiceTurnOutput:
        tts_fallback_lang = (
            "en-IN" if language_code in ("unknown", "auto", "") else language_code
        )
        record_session_metadata(
            session_id=session_id,
            channel="voice",
            language=language_code or "unknown",
        )
        try:
            stt = self.voice_adapter.transcribe(
                audio_bytes=audio_bytes,
                language_code=language_code,
                keyterms=[
                    "CallDoc",
                    "Dr. Meera Nair",
                    "appointment",
                    "gmail.com",
                    "yahoo.com",
                    "outlook.com",
                    "at the rate",
                    "dot com",
                    "reschedule",
                    "morning",
                    "afternoon",
                    "checkup",
                ],
            )
            self._audio_failures_by_session[session_id] = 0
        except (VoiceSilenceError, VoiceUnclearSpeechError):
            failures = self._audio_failures_by_session.get(session_id, 0) + 1
            self._audio_failures_by_session[session_id] = failures
            if failures > self.max_audio_retries:
                reply = trouble_hearing_text(tts_fallback_lang)
                tts = self.voice_adapter.synthesize(reply, language_code=tts_fallback_lang)
                return VoiceTurnOutput(
                    session_id=session_id,
                    transcript="",
                    reply_text=reply,
                    audio_bytes=tts.audio_bytes,
                    language=tts_fallback_lang,
                    escalated=True,
                )
            reply = unclear_speech_text(tts_fallback_lang)
            tts = self.voice_adapter.synthesize(reply, language_code=tts_fallback_lang)
            return VoiceTurnOutput(
                session_id=session_id,
                transcript="",
                reply_text=reply,
                audio_bytes=tts.audio_bytes,
                language=tts_fallback_lang,
            )
        except (VoiceTimeoutError, VoiceAdapterError):
            reply = timeout_error_text(tts_fallback_lang)
            return VoiceTurnOutput(
                session_id=session_id,
                transcript="",
                reply_text=reply,
                audio_bytes=b"",
                language=tts_fallback_lang,
                escalated=True,
            )

        reply_lang = (
            stt.language_code
            if language_code in ("unknown", "auto", "")
            else language_code
        )
        pending_prefix = self._pending_transcript_by_session.pop(session_id, "")
        combined_transcript = (
            f"{pending_prefix} {stt.transcript}".strip() if pending_prefix else stt.transcript
        )
        if _looks_incomplete_utterance(combined_transcript) and len(combined_transcript) < 200:
            self._pending_transcript_by_session[session_id] = combined_transcript
            return VoiceTurnOutput(
                session_id=session_id,
                transcript="",
                reply_text="",
                audio_bytes=b"",
                language=reply_lang,
            )

        turn = self.runner.handle_turn(
            session_id=session_id,
            user_text=combined_transcript,
            channel="voice",
            language=reply_lang,
        )
        tts = self.voice_adapter.synthesize(
            turn.reply_text, language_code=reply_lang
        )
        return VoiceTurnOutput(
            session_id=session_id,
            transcript=combined_transcript,
            reply_text=turn.reply_text,
            audio_bytes=tts.audio_bytes,
            language=reply_lang,
            pending_confirmation=turn.pending_confirmation,
            escalated=turn.escalated,
            booking_receipt=turn.booking_receipt,
            end_call=turn.end_call,
        )
