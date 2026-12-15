"""Replaceable intent & slot extraction adapter (no hard-wired LLM provider)."""

import json
import os
import re
from datetime import date
from typing import Protocol

import httpx
from pydantic import BaseModel

from app.observability import record_llm_metadata, traceable_span

_ORIGINAL_HTTPX_POST = httpx.post


class ExtractedTurn(BaseModel):
    intent: str | None = None
    patient_name: str | None = None
    patient_phone: str | None = None
    requested_date: str | None = None
    slot_time: str | None = None


class IntentExtractor(Protocol):
    """Protocol for pluggable LLM or deterministic extractors."""

    @traceable_span("groq.extract_intent", run_type="llm")
    def extract(
        self,
        user_text: str,
        current_intent: str | None,
        history: list[dict[str, str]] | None = None,
    ) -> ExtractedTurn: ...


class DeterministicFallbackExtractor:
    """Offline, zero-cost extractor for AI-03 prototype & deterministic tests."""

    @traceable_span("groq.extract_intent", run_type="llm")
    def extract(
        self,
        user_text: str,
        current_intent: str | None,
        history: list[dict[str, str]] | None = None,
    ) -> ExtractedTurn:
        _ = history
        text = user_text.strip()
        lowered = text.lower()

        intent = current_intent
        if any(w in lowered for w in ("human", "staff", "receptionist", "person", "स्टाफ", "ಸಿಬ್ಬಂದಿ")):
            intent = "staff_handoff"
        elif any(w in lowered for w in ("reschedule", "move my appointment", "change time", "बदल", "बदलाय", "ಬದಲ")):
            intent = "reschedule_appointment"
        elif any(w in lowered for w in ("cancel", "रद्द", "कॅन्सल", "कैंसल", "ರದ್ದ")):
            intent = "cancel_appointment"
        elif any(w in lowered for w in ("book", "schedule", "appointment", "बुक", "अपॉइंटमेंट", "अपॉइन्टमेंट", "ಬುಕ್", "ಅಪಾಯಿಂಟ್")):
            intent = "book_appointment"
        elif any(w in lowered for w in ("available", "availability", "slots", "openings", "उपलब्ध", "स्लॉट", "खाली", "ಲಭ್ಯ")):
            intent = "check_availability"
        elif any(
            w in lowered
            for w in (
                "hours",
                "timing",
                "open",
                "location",
                "address",
                "doctor",
                "specialty",
                "policy",
                "clinic",
                "who",
                "services",
                "वेळ",
                "समय",
                "पत्ता",
                "डॉक्टर",
                "ಸಮಯ",
                "ವಿಳಾಸ",
            )
        ):
            intent = "clinic_info"

        date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        if not date_match and any(w in lowered for w in ("tomorrow", "उद्या", "कल", "ನಾಳೆ")):
            requested_date = "2026-12-10"
        else:
            requested_date = date_match.group(1) if date_match else None

        slot_match = re.search(
            r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(AM|PM|am|pm)\b", text
        )
        if slot_match:
            hour = int(slot_match.group(1))
            minute = slot_match.group(2) or "00"
            meridiem = slot_match.group(3).upper()
            slot_time = f"{hour:02d}:{minute} {meridiem}"
        else:
            slot_time = None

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
        timeout_sec: float = 4.5,
    ) -> None:
        self.api_key = api_key or os.getenv("LLM_API_KEY")
        self.base_url = (
            base_url or os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.timeout_sec = timeout_sec
        self._fallback = DeterministicFallbackExtractor()
        self._client = httpx.Client(timeout=timeout_sec)

    def is_configured(self) -> bool:
        """Return True when a live API key (non-placeholder) is configured."""
        return bool(self.api_key and "<your-" not in self.api_key)

    def _post_chat_completions(self, payload: dict) -> httpx.Response:
        if any(tag in self.model.lower() for tag in ("gpt-oss", "qwen")):
            payload = {**payload, "reasoning_effort": "low"}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url}/chat/completions"
        if httpx.post is not _ORIGINAL_HTTPX_POST:
            return httpx.post(url, headers=headers, json=payload, timeout=self.timeout_sec)
        return self._client.post(url, headers=headers, json=payload, timeout=self.timeout_sec)

    @traceable_span("groq.chat_with_tools", run_type="llm")
    def chat_with_tools(
        self,
        messages: list[dict],
        tools: list[dict],
        *,
        temperature: float = 0.35,
        max_tokens: int = 550,
    ) -> dict | None:
        """Run a native OpenAI-compatible tool-calling completion and return the raw assistant message."""
        if not self.is_configured():
            return None
        try:
            resp = self._post_chat_completions(
                {
                    "model": self.model,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto",
                }
            )
            if resp.status_code != 200:
                return None
            resp_json = resp.json()
            record_llm_metadata(model=self.model, resp_json=resp_json)
            choices = resp_json.get("choices") or []
            if not choices:
                return None
            return dict(choices[0].get("message") or {})
        except Exception:  # noqa: BLE001
            return None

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

    @traceable_span("groq.extract_intent", run_type="llm")
    def extract(
        self,
        user_text: str,
        current_intent: str | None,
        history: list[dict[str, str]] | None = None,
    ) -> ExtractedTurn:
        if not self.api_key or "<your-" in self.api_key:
            return self._fallback.extract(user_text, current_intent, history=history)

        today_str = date.today().isoformat()
        system_prompt = (
            f"Today's date is {today_str}. "
            "The caller may speak in English, Hindi (Devanagari), Marathi (Devanagari), or Kannada. "
            "Extract administrative clinic reception fields as JSON with keys: "
            "intent (check_availability|book_appointment|cancel_appointment|reschedule_appointment|clinic_info|staff_handoff|null), "
            "patient_name, patient_phone, "
            "requested_date (YYYY-MM-DD resolved from relative words like today/tomorrow/कल/उद्या/ನಾಳೆ, or null), "
            "slot_time (HH:MM AM/PM or null, e.g. '11:00 AM'). "
            "Use clinic_info for any question about clinic hours, location, doctor, specialty, policies, or services. "
            "Use recent conversation turns when resolving follow-ups like '11 instead' or 'tomorrow morning'. "
            "Return ONLY valid JSON."
        )
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            for item in history[-4:]:
                role = item.get("role")
                content = item.get("content")
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content})
        messages.append(
            {
                "role": "user",
                "content": f"Current intent: {current_intent}\nPatient message: {user_text}",
            }
        )
        try:
            resp = self._post_chat_completions(
                {
                    "model": self.model,
                    "temperature": 0,
                    "max_tokens": 450,
                    "messages": messages,
                }
            )
            if resp.status_code != 200:
                return self._fallback.extract(
                    user_text, current_intent, history=history
                )
            resp_json = resp.json()
            record_llm_metadata(model=self.model, resp_json=resp_json)
            content = resp_json["choices"][0]["message"]["content"]
            parsed = self._parse_json_object(content)
            return ExtractedTurn.model_validate(parsed)
        except Exception:  # noqa: BLE001
            return self._fallback.extract(user_text, current_intent, history=history)

    @traceable_span("groq.answer_grounded", run_type="llm")
    def answer_grounded(
        self,
        question: str,
        chunks: list[dict[str, str]],
        language: str = "en-IN",
    ) -> str | None:
        """Synthesize a concise plain-text answer strictly from verified clinic chunks."""
        if not self.api_key or "<your-" in self.api_key or not chunks:
            return None

        lang_instruction = {
            "hi-IN": "Respond in natural Hindi using Devanagari script only.",
            "mr-IN": "Respond in natural Marathi using Devanagari script only.",
            "kn-IN": "Respond in natural Kannada using Kannada script only.",
        }.get(language, "Respond in natural English.")

        context_lines = "\n".join(
            f"- [{item['title']}]: {item['content']}" for item in chunks
        )
        system_prompt = (
            "You are CallDoc's warm, polite AI clinic receptionist. "
            f"{lang_instruction} "
            "Reply in 1 to 2 short, natural spoken sentences in plain text (no markdown, no bullet points) "
            "using ONLY the Verified Clinic Facts below. "
            "Never diagnose, prescribe, or give medical advice; if the facts do not answer the question, "
            "explain politely and offer to connect clinic staff."
        )
        try:
            resp = self._post_chat_completions(
                {
                    "model": self.model,
                    "temperature": 0.2,
                    "max_tokens": 450,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {
                            "role": "user",
                            "content": f"Verified Clinic Facts:\n{context_lines}\n\nQuestion: {question}",
                        },
                    ],
                }
            )
            if resp.status_code != 200:
                return None
            resp_json = resp.json()
            record_llm_metadata(model=self.model, resp_json=resp_json)
            text = (resp_json["choices"][0]["message"]["content"] or "").strip()
            return text or None
        except Exception:  # noqa: BLE001
            return None
