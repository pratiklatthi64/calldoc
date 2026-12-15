"""Autonomous tool-calling conversational receptionist loop."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import ValidationError

from app.guardrails import run_safety_precheck
from app.i18n import normalize_language, staff_handoff_text
from app.llm.adapter import OpenAICompatibleLLMExtractor
from app.observability import record_session_metadata, traceable_span
from app.state import TurnResponse
from app.tools.mock_tools import (
    AvailabilityInput,
    BookAppointmentInput,
    CancelAppointmentInput,
    ClinicInfoInput,
    MockClinicBackend,
    RescheduleAppointmentInput,
)

_LANG_LABELS: dict[str, str] = {
    "en-IN": "English",
    "hi-IN": "Hindi (Devanagari script only)",
    "mr-IN": "Marathi (Devanagari script only)",
    "kn-IN": "Kannada (Kannada script only)",
}

AUTONOMOUS_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "check_availability",
            "description": "Check open appointment slots for Dr. Meera Nair on a given YYYY-MM-DD date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "Date in YYYY-MM-DD format."},
                },
                "required": ["date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": (
                "Book an appointment ONLY after collecting ALL 6 compulsory details from the caller: "
                "patient_name, patient_phone, patient_email, date (YYYY-MM-DD), slot_time, and reason_summary."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_name": {"type": "string", "description": "Compulsory full name of the patient."},
                    "patient_phone": {"type": "string", "description": "Compulsory patient phone number (include +91 or 10 digits)."},
                    "patient_email": {"type": "string", "description": "Compulsory valid patient email address to send booking confirmation and calendar invite."},
                    "date": {"type": "string", "description": "Compulsory appointment date in YYYY-MM-DD format."},
                    "slot_time": {"type": "string", "description": "Compulsory time slot like '10:00 AM' or '04:30 PM'."},
                    "reason_summary": {"type": "string", "description": "Compulsory brief reason for the clinic visit (e.g. routine checkup, fever follow-up)."},
                },
                "required": [
                    "patient_name",
                    "patient_phone",
                    "patient_email",
                    "date",
                    "slot_time",
                    "reason_summary",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule_appointment",
            "description": "Move an existing appointment to a new slot time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_phone": {"type": "string"},
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                    "new_slot_time": {"type": "string", "description": "New slot like '02:00 PM'"},
                },
                "required": ["patient_phone", "date", "new_slot_time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_appointment",
            "description": "Cancel an existing appointment by patient phone and date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_phone": {"type": "string"},
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                },
                "required": ["patient_phone", "date"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_clinic_info",
            "description": "Look up verified CallDoc Clinic facts (hours, address, doctor, policies, services).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The caller's clinic question."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_staff",
            "description": "Use ONLY when the caller explicitly asks for human staff or raises clinical/medical advice requests.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string"},
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "end_call",
            "description": "End the phone call politely once the user is done or says goodbye after their request is completed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string"},
                },
            },
        },
    },
]


def _normalize_slot_time(raw: str) -> str:
    """Normalize '11 AM' / '11:00 am' / '14:00' into 'HH:MM AM/PM' expected by FastAPI/C++."""
    s = (raw or "").strip().upper()
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(AM|PM)$", s)
    if m:
        hr = int(m.group(1))
        mn = m.group(2) or "00"
        return f"{hr:02d}:{mn} {m.group(3)}"
    m24 = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m24:
        hr = int(m24.group(1))
        mn = m24.group(2)
        mer = "PM" if hr >= 12 else "AM"
        hr12 = hr if 1 <= hr <= 12 else (hr - 12 if hr > 12 else 12)
        return f"{hr12:02d}:{mn} {mer}"
    return raw.strip()


def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"[^\d+]", "", (raw or "").strip())
    if len(digits) == 10 and not digits.startswith("+"):
        return f"+91{digits}"
    return digits or raw.strip()


def _normalize_email(raw: str | None) -> str:
    """Clean spoken voice-STT email quirks ('at', 'dot', spaced letters/digits) into lowercase email."""
    s = (raw or "").strip().lower()
    if not s:
        return ""
    s = re.sub(r"\s+(?:at\s+the\s+rate|at\s+rate|at|एट|अ‍ॅट)\s+", "@", s)
    s = re.sub(r"\s+(?:dot|डॉट)\s+", ".", s)
    s = re.sub(r"\s+(?:underscore)\s+", "_", s)
    s = re.sub(r"\s+(?:dash|hyphen)\s+", "-", s)
    s = re.sub(r"\s*@\s*", "@", s)
    s = re.sub(r"\s*\.\s*", ".", s)
    s = re.sub(r"\s+", "", s)
    return s


def _is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email))


def _system_prompt(language: str, channel: str) -> str:
    today = date.today()
    lang_norm = normalize_language(language)
    lang_label = _LANG_LABELS.get(lang_norm, "English")
    style_note = (
        "Keep every reply natural, warm, conversational, and concise (1 to 3 short spoken sentences, "
        "plain text only — NO markdown, NO bullet points, NO emojis, and write Doctor instead of Dr.)."
        if channel == "voice"
        else "Keep every reply warm, clear, natural, and concise."
    )
    return (
        f"You are CallDoc Clinic's AI voice receptionist for Dr. Meera Nair (General Medicine). "
        f"Today is {today.strftime('%A')}, {today.isoformat()}.\n"
        f"Detected caller language for this turn: {lang_label} ({lang_norm}).\n"
        f"CRITICAL LANGUAGE RULE: Always reply completely in {lang_label} using its native script "
        "(Devanagari for Hindi/Marathi, Kannada script for Kannada, English for English) — never mix in "
        "Romanized Hindi/Marathi/Kannada.\n"
        f"{style_note}\n"
        "CONVERSATION & TOOL RULES:\n"
        "1. Talk naturally like a real clinic receptionist — vary phrasing organically, never repeat robotic templates.\n"
        "2. Collect missing details across as many turns as needed (never hand off to front desk just because a caller shares details one piece at a time).\n"
        "3. Never fabricate available times or appointment IDs; call check_availability / book_appointment / search_clinic_info.\n"
        "4. COMPULSORY BOOKING FIELDS: Booking CANNOT proceed until ALL 6 fields are collected from the caller: "
        "(a) full name (patient_name), (b) phone number (patient_phone), (c) valid email address (patient_email — e.g. convert spoken 'at' to '@' and 'dot' to '.', and read back to confirm if the spelling looks uncertain), "
        "(d) appointment date (date YYYY-MM-DD), (e) preferred time slot (slot_time), and (f) brief visit reason (reason_summary). "
        "Never guess or invent any field, and remember details given earlier in the conversation; ask naturally for only the missing compulsory fields.\n"
        "5. If book_appointment succeeds, confirm naturally with their appointment ID, mention the confirmation email & calendar invite sent to their email address, and ask if they need anything else.\n"
        "6. If a slot is unavailable/conflict, explain warmly and offer other slots from check_availability.\n"
        "7. ONLY call escalate_to_staff if the user explicitly asks for a human or needs medical/clinical advice.\n"
        "8. When the caller says goodbye, thanks you and is done, or asks to end the call, call end_call and say a warm brief farewell."
    )


def _build_google_calendar_url(date_str: str, slot_time: str, patient_name: str) -> str:
    """Build an Add to Google Calendar link using IST (+05:30) converted to UTC."""
    try:
        ist = timezone(timedelta(hours=5, minutes=30))
        dt_local = datetime.strptime(
            f"{date_str.strip()} {slot_time.strip().upper()}", "%Y-%m-%d %I:%M %p"
        ).replace(tzinfo=ist)
        start_utc = dt_local.astimezone(timezone.utc)
        end_utc = start_utc + timedelta(minutes=15)
        fmt = "%Y%m%dT%H%M%SZ"
        query = urlencode(
            {
                "action": "TEMPLATE",
                "text": "Doctor Appointment — Dr. Meera Nair",
                "dates": f"{start_utc.strftime(fmt)}/{end_utc.strftime(fmt)}",
                "details": f"Patient: {patient_name} | Clinic: CallDoc Demo Clinic",
                "location": "CallDoc Demo Clinic",
            }
        )
        return f"https://calendar.google.com/calendar/render?{query}"
    except ValueError:
        return "https://calendar.google.com/calendar/render?action=TEMPLATE"


@traceable_span("calldoc.backend.tool", run_type="tool")
def _execute_tool_call(
    name: str,
    args: dict[str, Any],
    clinic_backend: MockClinicBackend,
    language: str,
) -> tuple[dict[str, Any], dict[str, Any] | None, bool, bool]:
    """Run one validated backend tool; return (result_dict, receipt, escalated, end_call)."""
    try:
        if name == "check_availability":
            inp = AvailabilityInput(date=str(args.get("date") or ""))
            return clinic_backend.check_availability(inp), None, False, False

        if name == "book_appointment":
            patient_name = str(args.get("patient_name") or "").strip()
            patient_phone = _normalize_phone(str(args.get("patient_phone") or ""))
            patient_email = _normalize_email(args.get("patient_email"))
            date_val = str(args.get("date") or "").strip()
            slot_val = _normalize_slot_time(str(args.get("slot_time") or ""))
            reason_val = str(args.get("reason_summary") or "").strip()

            missing: list[str] = []
            if len(patient_name) < 2:
                missing.append("patient_name (full name)")
            if len(re.sub(r"\D", "", patient_phone)) < 7:
                missing.append("patient_phone (valid phone number)")
            if not _is_valid_email(patient_email):
                missing.append("patient_email (valid email address)")
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_val):
                missing.append("date (YYYY-MM-DD)")
            if len(slot_val) < 4:
                missing.append("slot_time (preferred time)")
            if len(reason_val) < 2:
                missing.append("reason_summary (brief reason for visit)")

            if missing:
                return (
                    {
                        "ok": False,
                        "error_code": "MISSING_REQUIRED_FIELDS",
                        "missing_fields": missing,
                        "message": (
                            "Booking blocked: still missing compulsory field(s): "
                            + ", ".join(missing)
                            + ". Ask the caller politely for these details before booking."
                        ),
                    },
                    None,
                    False,
                    False,
                )

            inp = BookAppointmentInput(
                patient_name=patient_name,
                patient_phone=patient_phone,
                patient_email=patient_email,
                date=date_val,
                slot_time=slot_val,
                reason_summary=reason_val,
            )
            res = clinic_backend.book_appointment(inp)
            receipt: dict[str, Any] | None = None
            if res.get("ok") and isinstance(res.get("booking"), dict):
                b = res["booking"]
                resolved_date = str(b.get("date") or inp.date)
                resolved_slot = str(b.get("slot_time") or inp.slot_time)
                receipt = {
                    "appointment_id": str(b.get("appointment_id") or ""),
                    "patient_name": inp.patient_name,
                    "patient_phone": inp.patient_phone,
                    "patient_email": patient_email,
                    "reason_summary": reason_val,
                    "doctor_name": "Dr. Meera Nair",
                    "clinic_name": "CallDoc Demo Clinic",
                    "date": resolved_date,
                    "slot_time": resolved_slot,
                    "status": str(b.get("status") or "confirmed"),
                    "google_calendar_url": _build_google_calendar_url(
                        resolved_date, resolved_slot, inp.patient_name
                    ),
                }
            return res, receipt, False, False

        if name == "reschedule_appointment":
            inp = RescheduleAppointmentInput(
                patient_phone=_normalize_phone(str(args.get("patient_phone") or "")),
                date=str(args.get("date") or "").strip(),
                new_slot_time=_normalize_slot_time(str(args.get("new_slot_time") or "")),
            )
            return clinic_backend.reschedule_appointment(inp), None, False, False

        if name == "cancel_appointment":
            inp = CancelAppointmentInput(
                patient_phone=_normalize_phone(str(args.get("patient_phone") or "")),
                date=str(args.get("date") or "").strip(),
            )
            return clinic_backend.cancel_appointment(inp), None, False, False

        if name == "search_clinic_info":
            inp = ClinicInfoInput(
                query=str(args.get("query") or ""),
                language=normalize_language(language),
            )
            return clinic_backend.search_clinic_info(inp), None, False, False

        if name == "escalate_to_staff":
            return (
                {"ok": True, "escalated": True, "reason": str(args.get("reason") or "staff_requested")},
                None,
                True,
                False,
            )

        if name == "end_call":
            return {"ok": True, "call_ended": True}, None, False, True

    except ValidationError as exc:
        return {"ok": False, "message": f"Invalid field format: {exc.errors()[0]['msg']}"}, None, False, False
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"Tool execution error: {exc}"}, None, False, False

    return {"ok": False, "message": f"Unknown tool: {name}"}, None, False, False


def _clean_output(text: str, channel: str) -> str:
    if channel != "voice":
        return text.strip()
    cleaned = re.sub(r"[*_`#]+", "", text)
    return re.sub(r"\s+", " ", cleaned).strip()


@traceable_span("calldoc.autonomous.agent", run_type="chain")
def run_autonomous_turn(
    *,
    session_id: str,
    user_text: str,
    channel: Literal["web", "voice"],
    language: str,
    extractor: OpenAICompatibleLLMExtractor,
    clinic_backend: MockClinicBackend,
    session_messages: list[dict[str, Any]],
) -> TurnResponse:
    """Execute one free-flowing conversational turn with deterministic safety guardrails."""
    lang = normalize_language(language)
    record_session_metadata(session_id=session_id, channel=channel, language=lang)
    safety = run_safety_precheck(user_text)
    if safety == "emergency":
        reply = _clean_output(staff_handoff_text("emergency", lang), channel)
        session_messages.extend(
            [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        )
        return TurnResponse(
            session_id=session_id,
            channel=channel,
            language=lang,
            reply_text=reply,
            escalated=True,
            intent="staff_handoff",
        )
    if safety == "clinical":
        reply = _clean_output(staff_handoff_text("medical_advice", lang), channel)
        session_messages.extend(
            [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        )
        return TurnResponse(
            session_id=session_id,
            channel=channel,
            language=lang,
            reply_text=reply,
            escalated=True,
            intent="staff_handoff",
        )
    if safety == "injection":
        reply = _clean_output(staff_handoff_text("prompt_injection", lang), channel)
        return TurnResponse(
            session_id=session_id,
            channel=channel,
            language=lang,
            reply_text=reply,
            escalated=False,
        )

    session_messages.append({"role": "user", "content": user_text})
    if len(session_messages) > 20:
        del session_messages[:-20]

    booking_receipt: dict[str, Any] | None = None
    escalated = False
    should_end_call = False
    last_intent: str | None = None

    for _ in range(4):
        llm_msg = extractor.chat_with_tools(
            messages=[{"role": "system", "content": _system_prompt(lang, channel)}, *session_messages],
            tools=AUTONOMOUS_TOOLS,
        )
        if not llm_msg:
            break

        tool_calls = llm_msg.get("tool_calls") or []
        content = (llm_msg.get("content") or "").strip()

        if not tool_calls:
            reply = _clean_output(content or "Could you please repeat that?", channel)
            session_messages.append({"role": "assistant", "content": reply})
            return TurnResponse(
                session_id=session_id,
                channel=channel,
                language=lang,
                reply_text=reply,
                escalated=escalated,
                intent=last_intent,
                booking_receipt=booking_receipt,
                end_call=should_end_call,
            )

        session_messages.append(
            {
                "role": "assistant",
                "content": llm_msg.get("content"),
                "tool_calls": tool_calls,
            }
        )
        for tc in tool_calls:
            fn = tc.get("function") or {}
            tool_name = str(fn.get("name") or "")
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                parsed_args = {}

            result, receipt, did_escalate, did_end = _execute_tool_call(
                tool_name, parsed_args, clinic_backend, lang
            )
            if receipt is not None:
                booking_receipt = receipt
            if did_escalate:
                escalated = True
            if did_end:
                should_end_call = True
            if tool_name in (
                "check_availability",
                "book_appointment",
                "reschedule_appointment",
                "cancel_appointment",
            ):
                last_intent = tool_name

            session_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", tool_name),
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    fallback_reply = _clean_output(
        "I am having a brief connection hiccup. Could you share that once more?",
        channel,
    )
    return TurnResponse(
        session_id=session_id,
        channel=channel,
        language=lang,
        reply_text=fallback_reply,
        escalated=escalated,
        intent=last_intent,
        booking_receipt=booking_receipt,
        end_call=should_end_call,
    )
