"""Secured FastAPI HTTP tool backend for LangGraph (AI-04)."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.llm.adapter import OpenAICompatibleLLMExtractor
from app.rag.retriever import ClinicKnowledgeRetriever, KnowledgeChunk, default_clinic_chunks
from app.tools.mock_tools import (
    AvailabilityInput,
    BookAppointmentInput,
    CancelAppointmentInput,
    ClinicInfoInput,
    RescheduleAppointmentInput,
)

_IST = timezone(timedelta(hours=5, minutes=30))


def _slot_label_to_utc_range(date_str: str, slot_time: str) -> tuple[str, str]:
    """Convert ('2026-12-10', '10:00 AM') in clinic IST into 15-min UTC ISO strings."""
    cleaned = slot_time.strip().upper()
    dt_local = datetime.strptime(f"{date_str} {cleaned}", "%Y-%m-%d %I:%M %p").replace(
        tzinfo=_IST
    )
    start_utc = dt_local.astimezone(timezone.utc)
    end_utc = (dt_local + timedelta(minutes=15)).astimezone(timezone.utc)
    return start_utc.isoformat().replace("+00:00", "Z"), end_utc.isoformat().replace(
        "+00:00", "Z"
    )


def _utc_iso_to_local_label(iso_str: str) -> str:
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(_IST)
    return dt.strftime("%I:%M %p")


def _normalize_service_url(raw_url: str) -> str:
    cleaned = raw_url.strip().rstrip("/")
    if not cleaned or "://" in cleaned:
        return cleaned
    scheme = "http" if (":" in cleaned or "." not in cleaned) else "https"
    return f"{scheme}://{cleaned}"


class FastApiClinicBackend:
    """Calls secured FastAPI endpoints instead of accessing Supabase directly."""

    def __init__(
        self,
        *,
        base_url: str,
        clinic_id: str,
        doctor_id: str,
        agent_token: str,
        timeout_sec: float = 8.0,
        transport: httpx.BaseTransport | None = None,
        retriever: ClinicKnowledgeRetriever | None = None,
    ) -> None:
        self.base_url = _normalize_service_url(base_url)
        self.clinic_id = clinic_id
        self.doctor_id = doctor_id
        self.agent_token = agent_token
        self.timeout_sec = timeout_sec
        self.retriever = retriever
        self._llm_responder = OpenAICompatibleLLMExtractor()
        self._chunks_cache: list[KnowledgeChunk] | None = None
        self._chunks_cache_at: float = 0.0
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout_sec,
            transport=transport,
            trust_env=False,
        )

    def _auth_headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.agent_token}",
            "X-Clinic-Id": self.clinic_id,
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    @staticmethod
    def _extract_error(response: httpx.Response) -> tuple[str, str]:
        try:
            body = response.json()
            err = body.get("error") or {}
            return str(err.get("code", "HTTP_ERROR")), str(
                err.get("message", f"Request failed ({response.status_code})")
            )
        except Exception:  # noqa: BLE001
            return "HTTP_ERROR", f"Request failed ({response.status_code})"

    def check_availability(self, data: AvailabilityInput) -> dict[str, Any]:
        try:
            resp = self._client.get(
                "/api/v1/availability",
                params={"doctorId": self.doctor_id, "date": data.date},
            )
        except httpx.TimeoutException:
            return {"ok": False, "message": "Availability check timed out."}
        except httpx.HTTPError:
            return {"ok": False, "message": "Unable to reach clinic scheduling service."}

        if resp.status_code != 200:
            code, msg = self._extract_error(resp)
            return {"ok": False, "error_code": code, "message": msg}

        raw_slots = resp.json().get("slots", [])
        labels = [_utc_iso_to_local_label(s["startsAt"]) for s in raw_slots]
        return {"ok": True, "date": data.date, "slots": labels}

    def book_appointment(
        self, data: BookAppointmentInput, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        try:
            starts_iso, ends_iso = _slot_label_to_utc_range(data.date, data.slot_time)
        except ValueError:
            return {
                "ok": False,
                "error_code": "VALIDATION_ERROR",
                "message": "Invalid date or time slot format.",
            }

        idem_key = idempotency_key or f"agent-book-{uuid.uuid4()}"
        patient_obj: dict[str, str] = {
            "fullName": data.patient_name,
            "phone": data.patient_phone,
        }
        if data.patient_email:
            patient_obj["email"] = data.patient_email
        payload = {
            "doctorId": self.doctor_id,
            "patient": patient_obj,
            "startsAt": starts_iso,
            "endsAt": ends_iso,
            "bookingSource": "voice",
            "reasonSummary": data.reason_summary or "Voice reception booking",
        }
        try:
            resp = self._client.post(
                "/api/v1/appointments",
                json=payload,
                headers=self._auth_headers(idempotency_key=idem_key),
            )
        except httpx.TimeoutException:
            return {"ok": False, "message": "Booking request timed out."}
        except httpx.HTTPError:
            return {"ok": False, "message": "Unable to reach clinic booking service."}

        if resp.status_code not in (200, 201):
            code, msg = self._extract_error(resp)
            return {"ok": False, "error_code": code, "message": msg}

        created = resp.json()
        return {
            "ok": True,
            "booking": {
                "appointment_id": created["id"],
                "date": data.date,
                "slot_time": data.slot_time,
                "status": created["status"],
            },
        }

    def _find_active_appointment_id(
        self, patient_phone: str, date_str: str
    ) -> str | None:
        resp = self._client.get(
            "/api/v1/appointments",
            params={"doctorId": self.doctor_id, "page": 1, "pageSize": 50},
            headers=self._auth_headers(),
        )
        if resp.status_code != 200:
            return None
        for appt in resp.json().get("data", []):
            if appt.get("status") not in ("requested", "confirmed"):
                continue
            starts_local = datetime.fromisoformat(
                str(appt["startsAt"]).replace("Z", "+00:00")
            ).astimezone(_IST)
            if starts_local.strftime("%Y-%m-%d") == date_str:
                return str(appt["id"])
        return None

    def cancel_appointment(self, data: CancelAppointmentInput) -> dict[str, Any]:
        try:
            appt_id = self._find_active_appointment_id(data.patient_phone, data.date)
            if not appt_id:
                return {
                    "ok": False,
                    "error_code": "NOT_FOUND",
                    "message": f"No active appointment found on {data.date}.",
                }
            resp = self._client.patch(
                f"/api/v1/appointments/{appt_id}",
                json={"status": "cancelled"},
                headers=self._auth_headers(),
            )
        except httpx.TimeoutException:
            return {"ok": False, "message": "Cancellation request timed out."}
        except httpx.HTTPError:
            return {"ok": False, "message": "Unable to reach clinic service."}

        if resp.status_code != 200:
            code, msg = self._extract_error(resp)
            return {"ok": False, "error_code": code, "message": msg}
        return {"ok": True, "status": "cancelled", "date": data.date}

    def reschedule_appointment(
        self, data: RescheduleAppointmentInput
    ) -> dict[str, Any]:
        try:
            starts_iso, ends_iso = _slot_label_to_utc_range(
                data.date, data.new_slot_time
            )
            appt_id = self._find_active_appointment_id(data.patient_phone, data.date)
            if not appt_id:
                return {
                    "ok": False,
                    "error_code": "NOT_FOUND",
                    "message": f"No active appointment found on {data.date}.",
                }
            resp = self._client.patch(
                f"/api/v1/appointments/{appt_id}",
                json={"startsAt": starts_iso, "endsAt": ends_iso},
                headers=self._auth_headers(),
            )
        except ValueError:
            return {
                "ok": False,
                "error_code": "VALIDATION_ERROR",
                "message": "Invalid date or new slot format.",
            }
        except httpx.TimeoutException:
            return {"ok": False, "message": "Reschedule request timed out."}
        except httpx.HTTPError:
            return {"ok": False, "message": "Unable to reach clinic service."}

        if resp.status_code != 200:
            code, msg = self._extract_error(resp)
            return {"ok": False, "error_code": code, "message": msg}
        return {
            "ok": True,
            "status": "confirmed",
            "date": data.date,
            "new_slot_time": data.new_slot_time,
        }

    def _load_live_chunks(self) -> list[KnowledgeChunk]:
        """Load active clinic knowledge chunks and clinic profile facts from FastAPI."""
        now = time.monotonic()
        if self._chunks_cache is not None and (now - self._chunks_cache_at) < 60.0:
            return self._chunks_cache
        chunks: list[KnowledgeChunk] = []
        try:
            kb_resp = self._client.get(
                "/api/v1/knowledge/chunks",
                headers=self._auth_headers(),
            )
            if kb_resp.status_code == 200:
                for row in kb_resp.json():
                    chunks.append(
                        KnowledgeChunk(
                            id=str(row["id"]),
                            clinic_id=str(row.get("clinicId") or self.clinic_id),
                            title=str(row["title"]),
                            content=str(row["content"]),
                            is_active=True,
                        )
                    )
        except httpx.HTTPError:
            pass

        try:
            ctx_resp = self._client.get("/api/v1/clinic-context")
            if ctx_resp.status_code == 200:
                ctx = ctx_resp.json()
                chunks.append(
                    KnowledgeChunk(
                        id="live-clinic-context",
                        clinic_id=self.clinic_id,
                        title="Clinic & Doctor Overview",
                        content=(
                            f"{ctx.get('clinicName', 'CallDoc Demo Clinic')} features "
                            f"{ctx.get('doctorName', 'Dr. Meera Nair')} "
                            f"({ctx.get('specialty', 'General Medicine')}) with "
                            f"{ctx.get('slotMinutes', 15)}-minute consultation slots in "
                            f"{ctx.get('timezone', 'Asia/Kolkata')}. "
                            f"Clinic phone: {ctx.get('clinicPhone', '+918041239000')}. "
                            "Patients can check availability, book, reschedule, or cancel appointments."
                        ),
                        is_active=True,
                    )
                )
        except httpx.HTTPError:
            pass

        if not chunks:
            for default_chunk in default_clinic_chunks():
                chunks.append(
                    default_chunk.model_copy(update={"clinic_id": self.clinic_id})
                )
        self._chunks_cache = chunks
        self._chunks_cache_at = now
        return chunks

    def search_clinic_info(self, data: ClinicInfoInput) -> dict[str, Any]:
        active_retriever = self.retriever or ClinicKnowledgeRetriever(
            chunks=self._load_live_chunks()
        )
        res = active_retriever.search(
            query=data.query, clinic_id=self.clinic_id, top_k=4
        )
        # Provide authorized clinic facts to LLM for natural conversational Q&A when configured
        live_facts = [
            {"title": c.title, "content": c.content}
            for c in active_retriever._chunks
            if c.is_active and c.clinic_id == self.clinic_id and c.patient_id is None
        ]
        llm_answer = self._llm_responder.answer_grounded(
            data.query, live_facts, language=data.language
        )
        if llm_answer:
            return {
                "ok": True,
                "answer": llm_answer,
                "sources": res.sources or [f["title"] for f in live_facts[:3]],
                "message": None,
            }

        return {
            "ok": res.grounded,
            "answer": res.answer,
            "sources": res.sources,
            "message": res.answer if not res.grounded else None,
        }
