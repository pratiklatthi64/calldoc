"""Voice session coordinator linking VoiceAdapter to LangGraph ReceptionSessionRunner."""

from pydantic import BaseModel

from app.graph import ReceptionSessionRunner
from app.voice.adapter import (
    VoiceAdapter,
    VoiceAdapterError,
    VoiceSilenceError,
    VoiceTimeoutError,
    VoiceUnclearSpeechError,
)


class VoiceTurnOutput(BaseModel):
    session_id: str
    transcript: str
    reply_text: str
    audio_bytes: bytes
    pending_confirmation: bool = False
    escalated: bool = False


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

    def handle_audio_turn(
        self,
        session_id: str,
        audio_bytes: bytes,
        language_code: str = "en-IN",
    ) -> VoiceTurnOutput:
        try:
            stt = self.voice_adapter.transcribe(
                audio_bytes=audio_bytes,
                language_code=language_code,
                keyterms=["CallDoc", "Dr. Meera Nair", "appointment", "reschedule"],
            )
            self._audio_failures_by_session[session_id] = 0
        except (VoiceSilenceError, VoiceUnclearSpeechError):
            failures = self._audio_failures_by_session.get(session_id, 0) + 1
            self._audio_failures_by_session[session_id] = failures
            if failures > self.max_audio_retries:
                reply = (
                    "I am having trouble hearing clearly. Let me connect you with our clinic staff."
                )
                tts = self.voice_adapter.synthesize(reply, language_code=language_code)
                return VoiceTurnOutput(
                    session_id=session_id,
                    transcript="",
                    reply_text=reply,
                    audio_bytes=tts.audio_bytes,
                    escalated=True,
                )
            reply = "I did not catch that clearly. Could you please repeat what you need?"
            tts = self.voice_adapter.synthesize(reply, language_code=language_code)
            return VoiceTurnOutput(
                session_id=session_id,
                transcript="",
                reply_text=reply,
                audio_bytes=tts.audio_bytes,
            )
        except (VoiceTimeoutError, VoiceAdapterError):
            reply = (
                "Our voice service is taking too long right now. "
                "Please try again or speak with our clinic staff."
            )
            return VoiceTurnOutput(
                session_id=session_id,
                transcript="",
                reply_text=reply,
                audio_bytes=b"",
                escalated=True,
            )

        turn = self.runner.handle_turn(
            session_id=session_id,
            user_text=stt.transcript,
            channel="voice",
            language=stt.language_code,
        )
        tts = self.voice_adapter.synthesize(
            turn.reply_text, language_code=stt.language_code
        )
        return VoiceTurnOutput(
            session_id=session_id,
            transcript=stt.transcript,
            reply_text=turn.reply_text,
            audio_bytes=tts.audio_bytes,
            pending_confirmation=turn.pending_confirmation,
            escalated=turn.escalated,
        )
