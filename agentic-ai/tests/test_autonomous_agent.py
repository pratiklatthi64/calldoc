"""TDD tests for autonomous LLM tool-calling receptionist, receipts, auto-hangup, and mid-call language switching."""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.graph import ReceptionSessionRunner
from app.llm.adapter import OpenAICompatibleLLMExtractor
from app.voice.adapter import VoiceSynthesis, VoiceTranscription
from app.voice.session import VoiceSessionCoordinator


class _FakeResponse:
    def __init__(self, message: dict[str, Any]) -> None:
        self._message = message
        self.status_code = 200

    def json(self) -> dict[str, Any]:
        return {"choices": [{"message": self._message}]}


def test_autonomous_agent_completes_multiturn_booking_returns_receipt_and_ends_call(
    monkeypatch,
) -> None:
    """Multi-turn collection (>2 turns) never drops to front desk, books via tool, emits receipt, and calls end_call."""
    call_sequence: list[dict[str, Any]] = [
        # Turn 1: patient wants appointment tomorrow (model asks naturally without hardcoded template)
        {"role": "assistant", "content": "Sure! What time tomorrow works best for you with Dr. Meera Nair?"},
        # Turn 2: patient gives time 10 AM (model checks or asks name & phone naturally — turn #2!)
        {"role": "assistant", "content": "Got it, 10:00 AM looks great. Could you share your name and phone number?"},
        # Turn 3: patient gives name only (turn #3 -> must NOT escalate to front desk!)
        {"role": "assistant", "content": "Thanks Aarav! And what phone number should I put on your booking?"},
        # Turn 4: caller gave phone, model tries booking WITHOUT email -> blocked cleanly!
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_book_missing_email",
                    "type": "function",
                    "function": {
                        "name": "book_appointment",
                        "arguments": json.dumps(
                            {
                                "patient_name": "Aarav Kulkarni",
                                "patient_phone": "+919876543210",
                                "date": "2026-12-10",
                                "slot_time": "10:00 AM",
                                "reason_summary": "General checkup",
                            }
                        ),
                    },
                }
            ],
        },
        # After rejection, agent asks caller for compulsory email address
        {
            "role": "assistant",
            "content": "Before I finalize the booking, could you please share your email address so we can send your confirmation and calendar invite?",
        },
        # Turn 5: caller gives email -> model books with ALL required fields including patient_email
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_book_1",
                    "type": "function",
                    "function": {
                        "name": "book_appointment",
                        "arguments": json.dumps(
                            {
                                "patient_name": "Aarav Kulkarni",
                                "patient_phone": "+919876543210",
                                "patient_email": "aarav.kulkarni@example.com",
                                "date": "2026-12-10",
                                "slot_time": "10:00 AM",
                                "reason_summary": "General checkup",
                            }
                        ),
                    },
                }
            ],
        },
        # After tool result -> natural unscripted confirmation
        {
            "role": "assistant",
            "content": "All set Aarav! Your 10:00 AM visit on 10 December with Dr. Meera Nair is booked, and we sent a confirmation email to aarav.kulkarni@example.com.",
        },
        # Turn 6: patient says thanks goodbye -> model calls end_call
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_end_1",
                    "type": "function",
                    "function": {"name": "end_call", "arguments": "{}"},
                }
            ],
        },
        {
            "role": "assistant",
            "content": "You're very welcome, take care and goodbye!",
        },
    ]
    recorded_payloads: list[dict[str, Any]] = []

    def _fake_post(url: str, headers=None, json=None, timeout=None):  # noqa: A002
        recorded_payloads.append(json)
        return _FakeResponse(call_sequence.pop(0))

    monkeypatch.setattr(httpx, "post", _fake_post)

    extractor = OpenAICompatibleLLMExtractor(
        api_key="gsk_live_test",
        base_url="https://api.groq.com/openai/v1",
        model="openai/gpt-oss-120b",
    )
    runner = ReceptionSessionRunner(extractor=extractor)

    r1 = runner.handle_turn("sess-auto-1", "Hi, can I see the doctor tomorrow?", channel="voice")
    r2 = runner.handle_turn("sess-auto-1", "10 AM please", channel="voice")
    r3 = runner.handle_turn("sess-auto-1", "I am Aarav Kulkarni", channel="voice")

    assert r1.escalated is False
    assert r2.escalated is False
    assert r3.escalated is False  # Never dumps to front desk after 2-3 casual turns!

    # Attempt without email must NOT book on backend
    r4 = runner.handle_turn("sess-auto-1", "My phone is 9876543210, general checkup", channel="voice")
    assert r4.booking_receipt is None
    assert len(runner.backend.bookings) == 0
    assert "email" in r4.reply_text.lower()

    r5 = runner.handle_turn("sess-auto-1", "aarav.kulkarni@example.com", channel="voice")
    assert r5.escalated is False
    assert r5.booking_receipt is not None
    assert len(runner.backend.bookings) == 1
    assert r5.booking_receipt["patient_name"] == "Aarav Kulkarni"
    assert r5.booking_receipt["patient_email"] == "aarav.kulkarni@example.com"
    assert r5.booking_receipt["slot_time"] == "10:00 AM"
    assert r5.booking_receipt["status"] == "confirmed"
    assert str(r5.booking_receipt.get("google_calendar_url", "")).startswith(
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
    )
    assert "Aarav" in r5.reply_text

    r6 = runner.handle_turn("sess-auto-1", "No thanks, bye!", channel="voice")
    assert r6.end_call is True
    assert "goodbye" in r6.reply_text.lower()
    assert recorded_payloads[0].get("tools")  # Native tool schema sent to LLM


def test_voice_coordinator_auto_switches_languages_mid_call_without_sticky_lock() -> None:
    """When language_code='unknown', every turn passes 'unknown' to STT so callers can switch EN -> MR -> KN seamlessly."""
    stt_lang_inputs: list[str] = []
    tts_lang_outputs: list[str] = []
    scripted_stt = iter(
        [
            VoiceTranscription(transcript="Hello doctor availability", language_code="en-IN"),
            VoiceTranscription(transcript="मला उद्या दहा वाजता बुक करायचे आहे", language_code="mr-IN"),
            VoiceTranscription(transcript="ಧನ್ಯವಾದಗಳು", language_code="kn-IN"),
        ]
    )

    class _SwitchingVoiceAdapter:
        def transcribe(self, audio_bytes: bytes, language_code: str = "en-IN", keyterms=None):
            stt_lang_inputs.append(language_code)
            return next(scripted_stt)

        def synthesize(self, text: str, language_code: str = "en-IN", speaker=None, sample_rate=None):
            tts_lang_outputs.append(language_code)
            return VoiceSynthesis(audio_bytes=b"WAV:" + language_code.encode("ascii"))

    class _EchoRunner:
        def handle_turn(self, session_id: str, user_text: str, channel: str = "voice", language: str = "en-IN"):
            from app.state import TurnResponse

            return TurnResponse(
                session_id=session_id,
                channel="voice",
                language=language,
                reply_text=f"reply[{language}]",
                booking_receipt={"appointment_id": "apt-1", "status": "confirmed"} if language == "mr-IN" else None,
                end_call=(language == "kn-IN"),
            )

    coord = VoiceSessionCoordinator(voice_adapter=_SwitchingVoiceAdapter(), runner=_EchoRunner())  # type: ignore[arg-type]

    o1 = coord.handle_audio_turn("sess-switch", b"\x01\x02", language_code="unknown")
    o2 = coord.handle_audio_turn("sess-switch", b"\x01\x02", language_code="unknown")
    o3 = coord.handle_audio_turn("sess-switch", b"\x01\x02", language_code="unknown")

    assert stt_lang_inputs == ["unknown", "unknown", "unknown"]
    assert tts_lang_outputs == ["en-IN", "mr-IN", "kn-IN"]
    assert o2.booking_receipt is not None
    assert o2.booking_receipt["appointment_id"] == "apt-1"
    assert o3.end_call is True


def test_coordinator_holds_incomplete_utterance_silently_and_normalizes_spoken_email() -> None:
    """Incomplete phrases wait silently for the caller to finish without interrupting."""
    from app.autonomous_agent import _normalize_email

    assert _normalize_email("p r a t i k latthi 12 at gmail dot com") == "pratiklatthi12@gmail.com"
    assert _normalize_email("asha dot sharma at the rate yahoo dot co dot in") == "asha.sharma@yahoo.co.in"

    stt_chunks = iter(
        [
            VoiceTranscription(transcript="My email is pratik at", language_code="en-IN"),
            VoiceTranscription(transcript="gmail dot com", language_code="en-IN"),
        ]
    )
    runner_inputs: list[str] = []

    class _TwoPartSTTAdapter:
        def transcribe(self, audio_bytes: bytes, language_code: str = "en-IN", keyterms=None):
            return next(stt_chunks)

        def synthesize(self, text: str, language_code: str = "en-IN", speaker=None, sample_rate=None):
            return VoiceSynthesis(audio_bytes=b"WAV:" + text.encode("utf-8"))

    class _CapturingRunner:
        def handle_turn(self, session_id: str, user_text: str, channel: str = "voice", language: str = "en-IN"):
            from app.state import TurnResponse

            runner_inputs.append(user_text)
            return TurnResponse(session_id=session_id, channel="voice", language=language, reply_text="Got your full email.")

    coord = VoiceSessionCoordinator(voice_adapter=_TwoPartSTTAdapter(), runner=_CapturingRunner())  # type: ignore[arg-type]

    part1 = coord.handle_audio_turn("sess-hold-1", b"\x01\x02", language_code="unknown")
    assert part1.reply_text == ""
    assert part1.audio_bytes == b""
    assert runner_inputs == []  # AI waited silently without interrupting!

    part2 = coord.handle_audio_turn("sess-hold-1", b"\x01\x02", language_code="unknown")
    assert runner_inputs == ["My email is pratik at gmail dot com"]
    assert part2.reply_text == "Got your full email."
    assert part2.audio_bytes.startswith(b"WAV:")

    # Trailing conjunctions ("and", "आणि", "और") also wait silently for full multi-part answer
    from app.voice.session import _looks_incomplete_utterance

    assert _looks_incomplete_utterance("My name is Pratik Latti and") is True
    assert _looks_incomplete_utterance("माझं नाव प्रतीक लाठी आहे आणि") is True
    assert _looks_incomplete_utterance("मेरा नाम प्रतीक है और") is True
