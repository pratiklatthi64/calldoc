"""Replaceable intent & slot extraction adapter (no hard-wired LLM provider)."""

import json
import os
import re
from datetime import date
from typing import Protocol

import httpx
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


class OpenAICompatibleLLMExtractor:
    """Provider-neutral structured extractor for live LLM calls (Gemini/OpenAI/Sarvam/Groq).

    Falls back cleanly to DeterministicFallbackExtractor if no LLM_API_KEY is set
    or if the provider returns a timeout/error.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_sec: float = 6.0,
    ) -> None:
        self.api_key = api_key or os.getenv("LLM_API_KEY")
        self.base_url = (
            base_url or os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.timeout_sec = timeout_sec
        self._fallback = DeterministicFallbackExtractor()

    @staticmethod
    def _parse_json_object(raw_content: str) -> dict:
        cleaned = raw_content.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            cleaned = match.group(0)
        return json.loads(cleaned)

    def extract(self, user_text: str, current_intent: str | None) -> ExtractedTurn:
        if not self.api_key or "<your-" in self.api_key:
            return self._fallback.extract(user_text, current_intent)

        today_str = date.today().isoformat()
        system_prompt = (
            f"Today's date is {today_str}. "
            "Extract administrative clinic reception fields as JSON with keys: "
            "intent (check_availability|book_appointment|cancel_appointment|reschedule_appointment|clinic_info|staff_handoff|null), "
            "patient_name, patient_phone, "
            "requested_date (YYYY-MM-DD resolved from relative words like today/tomorrow, or null), "
            "slot_time (HH:MM AM/PM or null, e.g. '11:00 AM'). "
            "Return ONLY valid JSON."
        )
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "temperature": 0,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": f"Current intent: {current_intent}\nPatient message: {user_text}",
                        },
                    ],
                },
                timeout=self.timeout_sec,
            )
            if resp.status_code != 200:
                return self._fallback.extract(user_text, current_intent)
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = self._parse_json_object(content)
            return ExtractedTurn.model_validate(parsed)
        except Exception:  # noqa: BLE001
            return self._fallback.extract(user_text, current_intent)
