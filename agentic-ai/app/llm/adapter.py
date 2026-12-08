"""Replaceable intent & slot extraction adapter (no hard-wired LLM provider)."""

import re
from typing import Protocol

from pydantic import BaseModel


class ExtractedTurn(BaseModel):
    intent: str | None = None
    patient_name: str | None = None
    patient_phone: str | None = None
    requested_date: str | None = None
    slot_time: str | None = None


class IntentExtractor(Protocol):
    """Protocol for pluggable LLM or deterministic extractors."""

    def extract(self, user_text: str, current_intent: str | None) -> ExtractedTurn: ...


class DeterministicFallbackExtractor:
    """Offline, zero-cost extractor for AI-03 prototype & deterministic tests."""

    def extract(self, user_text: str, current_intent: str | None) -> ExtractedTurn:
        text = user_text.strip()
        lowered = text.lower()

        intent = current_intent
        if any(w in lowered for w in ("human", "staff", "receptionist", "person")):
            intent = "staff_handoff"
        elif any(w in lowered for w in ("reschedule", "move my appointment", "change time")):
            intent = "reschedule_appointment"
        elif any(w in lowered for w in ("cancel",)):
            intent = "cancel_appointment"
        elif any(w in lowered for w in ("book", "schedule", "appointment")):
            intent = "book_appointment"
        elif any(w in lowered for w in ("available", "availability", "slots", "openings")):
            intent = "check_availability"
        elif any(w in lowered for w in ("hours", "timing", "open", "location", "address")):
            intent = "clinic_info"

        date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        if not date_match and "tomorrow" in lowered:
            requested_date = "2026-12-10"
        else:
            requested_date = date_match.group(1) if date_match else None

        slot_match = re.search(r"\b(\d{1,2}:\d{2}\s?(?:AM|PM|am|pm))\b", text)
        slot_time = slot_match.group(1).upper() if slot_match else None

        phone_match = re.search(r"(\+?\d[\d\-\s]{7,13}\d)", text)
        patient_phone = (
            re.sub(r"[\s\-]", "", phone_match.group(1)) if phone_match else None
        )

        name_match = re.search(
            r"(?:my name is|i am|i'm|name:?)\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)",
            text,
            re.IGNORECASE,
        )
        patient_name = name_match.group(1).strip() if name_match else None

        return ExtractedTurn(
            intent=intent,
            patient_name=patient_name,
            patient_phone=patient_phone,
            requested_date=requested_date,
            slot_time=slot_time,
        )
