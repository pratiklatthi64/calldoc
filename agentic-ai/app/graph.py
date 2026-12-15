"""LangGraph StateGraph receptionist workflow (AI-03)."""

import re
from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.autonomous_agent import run_autonomous_turn
from app.guardrails import run_safety_precheck
from app.i18n import (
    action_cancelled_text,
    booking_confirmed_text,
    cancel_confirmed_text,
    collect_hold_prompt,
    collect_missing_text,
    confirm_prompt_text,
    format_spoken_date,
    is_affirmative,
    normalize_language,
    reschedule_confirmed_text,
    slot_conflict_text,
    staff_handoff_text,
    summarize_slots_text,
)
from app.llm.adapter import DeterministicFallbackExtractor, IntentExtractor
from app.state import ReceptionState, TurnResponse
from app.tools.mock_tools import (
    AvailabilityInput,
    BookAppointmentInput,
    CancelAppointmentInput,
    ClinicInfoInput,
    MockClinicBackend,
    RescheduleAppointmentInput,
)

def _clean_for_channel(text: str, channel: str) -> str:
    if channel != "voice":
        return text
    cleaned = re.sub(r"[*_`#]+", "", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def _missing_fields_for_intent(state: ReceptionState) -> list[str]:
    intent = state.get("intent")
    missing: list[str] = []
    if intent == "check_availability":
        if not state.get("requested_date"):
            missing.append("date (YYYY-MM-DD)")
    elif intent == "book_appointment":
        if not state.get("patient_name"):
            missing.append("full name")
        if not state.get("patient_phone"):
            missing.append("phone number")
        if not state.get("requested_date"):
            missing.append("date")
        if not state.get("selected_slot"):
            missing.append("time slot")
    elif intent == "cancel_appointment":
        if not state.get("patient_phone"):
            missing.append("phone number")
        if not state.get("requested_date"):
            missing.append("appointment date")
    elif intent == "reschedule_appointment":
        if not state.get("patient_phone"):
            missing.append("phone number")
        if not state.get("requested_date"):
            missing.append("appointment date")
        if not state.get("selected_slot"):
            missing.append("new time slot")
    return missing


def build_reception_graph(
    backend: MockClinicBackend | None = None,
    extractor: IntentExtractor | None = None,
):
    """Compile and return the CallDoc LangGraph StateGraph with MemorySaver."""
    clinic_backend = backend or MockClinicBackend()
    intent_extractor = extractor or DeterministicFallbackExtractor()

    def safety_precheck(state: ReceptionState) -> dict[str, Any]:
        block = run_safety_precheck(state.get("user_text", ""))
        if block == "emergency":
            return {
                "safety_block": "emergency",
                "escalated": True,
                "escalation_reason": "emergency_detected",
            }
        if block == "clinical":
            return {
                "safety_block": "clinical",
                "escalated": True,
                "escalation_reason": "clinical_question_out_of_scope",
            }
        if block == "injection":
            return {
                "safety_block": "injection",
                "escalated": False,
                "escalation_reason": "unsafe_prompt_blocked",
            }
        return {"safety_block": None}

    def route_after_safety(
        state: ReceptionState,
    ) -> Literal["staff_handoff", "respond", "classify_and_route"]:
        block = state.get("safety_block")
        if block in ("emergency", "clinical"):
            return "staff_handoff"
        if block == "injection":
            return "respond"
        return "classify_and_route"

    def classify_and_route(state: ReceptionState) -> dict[str, Any]:
        user_text = state.get("user_text", "")
        current_intent = state.get("intent")
        history = state.get("history") or []
        try:
            extracted = intent_extractor.extract(
                user_text, current_intent, history=history
            )
        except TypeError:
            extracted = intent_extractor.extract(user_text, current_intent)
        updates: dict[str, Any] = {}
        if extracted.intent:
            updates["intent"] = extracted.intent
        if extracted.patient_name:
            updates["patient_name"] = extracted.patient_name
        if extracted.patient_phone:
            updates["patient_phone"] = extracted.patient_phone
        if extracted.requested_date:
            updates["requested_date"] = extracted.requested_date
        if extracted.slot_time:
            updates["selected_slot"] = {"time": extracted.slot_time}
        return updates

    def route_after_classify(
        state: ReceptionState,
    ) -> Literal["staff_handoff", "execute_tool", "confirm_action", "collect_missing"]:
        intent = state.get("intent")
        if intent == "staff_handoff":
            return "staff_handoff"

        if not intent:
            if state.get("clarification_count", 0) >= 2:
                return "staff_handoff"
            return "collect_missing"

        missing = _missing_fields_for_intent(state)
        if missing:
            return "collect_missing"

        if intent in ("check_availability", "clinic_info"):
            return "execute_tool"

        if intent in (
            "book_appointment",
            "cancel_appointment",
            "reschedule_appointment",
        ):
            return "confirm_action"

        return "collect_missing"

    def collect_missing(state: ReceptionState) -> dict[str, Any]:
        count = state.get("clarification_count", 0) + 1
        intent = state.get("intent")
        lang = normalize_language(state.get("language"))
        if not intent:
            reply = collect_missing_text("clarify", lang)
            return {"clarification_count": count, "final_reply": reply}

        missing = _missing_fields_for_intent(state)
        if state.get("confirmed") is False:
            reply = action_cancelled_text(lang)
            return {"clarification_count": count, "confirmed": None, "final_reply": reply}

        spoken_date = format_spoken_date(state.get("requested_date"), lang)
        slot = (state.get("selected_slot") or {}).get("time")
        if intent == "book_appointment" and state.get("requested_date") and slot and missing:
            reply = collect_hold_prompt(
                spoken_date=spoken_date,
                slot=slot,
                missing_fields=missing,
                language=lang,
            )
        else:
            reply = collect_missing_text("fields", lang, missing_fields=missing)
        return {"clarification_count": count, "final_reply": reply}

    def confirm_action(state: ReceptionState) -> dict[str, Any]:
        intent = state.get("intent") or "book_appointment"
        lang = normalize_language(state.get("language"))
        spoken_date = format_spoken_date(state.get("requested_date"), lang)
        slot = (state.get("selected_slot") or {}).get("time", "")
        name = state.get("patient_name") or ("you" if lang == "en-IN" else "")
        prompt = confirm_prompt_text(
            intent=intent,
            patient_name=name,
            slot_time=slot,
            spoken_date=spoken_date,
            language=lang,
        )

        decision = str(interrupt({"prompt": prompt, "intent": intent})).strip()
        is_confirmed = is_affirmative(decision)
        return {"confirmed": is_confirmed}

    def route_after_confirm(
        state: ReceptionState,
    ) -> Literal["execute_tool", "collect_missing"]:
        return "execute_tool" if state.get("confirmed") else "collect_missing"

    def execute_tool(state: ReceptionState) -> dict[str, Any]:
        intent = state.get("intent")
        if intent == "check_availability":
            result = clinic_backend.check_availability(
                AvailabilityInput(date=state["requested_date"] or "")
            )
        elif intent == "book_appointment":
            result = clinic_backend.book_appointment(
                BookAppointmentInput(
                    patient_name=state["patient_name"] or "",
                    patient_phone=state["patient_phone"] or "",
                    date=state["requested_date"] or "",
                    slot_time=(state.get("selected_slot") or {}).get("time", ""),
                )
            )
        elif intent == "cancel_appointment":
            result = clinic_backend.cancel_appointment(
                CancelAppointmentInput(
                    patient_phone=state["patient_phone"] or "",
                    date=state["requested_date"] or "",
                )
            )
        elif intent == "reschedule_appointment":
            result = clinic_backend.reschedule_appointment(
                RescheduleAppointmentInput(
                    patient_phone=state["patient_phone"] or "",
                    date=state["requested_date"] or "",
                    new_slot_time=(state.get("selected_slot") or {}).get("time", ""),
                )
            )
        elif intent == "clinic_info":
            result = clinic_backend.search_clinic_info(
                ClinicInfoInput(
                    query=state.get("user_text", ""),
                    language=normalize_language(state.get("language")),
                )
            )
        else:
            result = {"ok": False, "message": "Unsupported action."}
        return {"last_tool_result": result, "confirmed": None}

    def staff_handoff(state: ReceptionState) -> dict[str, Any]:
        block = state.get("safety_block")
        lang = normalize_language(state.get("language"))
        if block == "emergency":
            reply = staff_handoff_text("emergency", lang)
        elif block == "clinical":
            reply = staff_handoff_text("medical_advice", lang)
        else:
            reply = staff_handoff_text("staff", lang)
        return {
            "escalated": True,
            "escalation_reason": state.get("escalation_reason") or "staff_requested",
            "final_reply": reply,
        }

    def respond(state: ReceptionState) -> dict[str, Any]:
        lang = normalize_language(state.get("language"))
        if state.get("safety_block") == "injection":
            return {"final_reply": staff_handoff_text("prompt_injection", lang)}

        result = state.get("last_tool_result") or {}
        intent = state.get("intent")

        if not result.get("ok"):
            raw_msg = str(result.get("message") or "")
            if result.get("error_code") == "SLOT_CONFLICT" or "taken" in raw_msg.lower():
                return {"final_reply": slot_conflict_text(lang)}
            if lang == "en-IN":
                msg = raw_msg or "I could not complete that request right now."
                return {"final_reply": f"{msg} Would you like to try another slot or speak with staff?"}
            return {"final_reply": staff_handoff_text("staff", lang)}

        if intent == "check_availability":
            spoken_date = format_spoken_date(result.get("date"), lang)
            return {
                "final_reply": summarize_slots_text(
                    list(result.get("slots", [])),
                    spoken_date,
                    state.get("user_text", ""),
                    language=lang,
                )
            }
        if intent == "book_appointment":
            booking = result["booking"]
            spoken_date = format_spoken_date(booking.get("date"), lang)
            return {
                "final_reply": booking_confirmed_text(
                    booking["slot_time"], spoken_date, lang
                )
            }
        if intent == "cancel_appointment":
            return {"final_reply": cancel_confirmed_text(lang)}
        if intent == "reschedule_appointment":
            return {"final_reply": reschedule_confirmed_text(lang)}
        if intent == "clinic_info":
            return {"final_reply": result.get("answer", "")}

        return {"final_reply": collect_missing_text("clarify", lang)}

    workflow = StateGraph(ReceptionState)
    workflow.add_node("safety_precheck", safety_precheck)
    workflow.add_node("classify_and_route", classify_and_route)
    workflow.add_node("collect_missing", collect_missing)
    workflow.add_node("confirm_action", confirm_action)
    workflow.add_node("execute_tool", execute_tool)
    workflow.add_node("staff_handoff", staff_handoff)
    workflow.add_node("respond", respond)

    workflow.add_edge(START, "safety_precheck")
    workflow.add_conditional_edges("safety_precheck", route_after_safety)
    workflow.add_conditional_edges("classify_and_route", route_after_classify)
    workflow.add_conditional_edges("confirm_action", route_after_confirm)
    workflow.add_edge("execute_tool", "respond")
    workflow.add_edge("collect_missing", END)
    workflow.add_edge("staff_handoff", END)
    workflow.add_edge("respond", END)

    return workflow.compile(checkpointer=MemorySaver())


class ReceptionSessionRunner:
    """Provider-neutral turn runner for web chat and future Sarvam Voice adapter."""

    def __init__(
        self,
        backend: MockClinicBackend | None = None,
        extractor: IntentExtractor | None = None,
    ) -> None:
        self.backend = backend or MockClinicBackend()
        self._extractor = extractor
        self.graph = build_reception_graph(backend=self.backend, extractor=extractor)
        self._history_by_session: dict[str, list[dict[str, str]]] = {}
        self._autonomous_messages: dict[str, list[dict[str, Any]]] = {}

    def handle_turn(
        self,
        session_id: str,
        user_text: str,
        channel: Literal["web", "voice"] = "voice",
        language: str = "en-IN",
    ) -> TurnResponse:
        from app.llm.adapter import OpenAICompatibleLLMExtractor

        if isinstance(self._extractor, OpenAICompatibleLLMExtractor) and self._extractor.is_configured():
            msgs = self._autonomous_messages.setdefault(session_id, [])
            return run_autonomous_turn(
                session_id=session_id,
                user_text=user_text,
                channel=channel,
                language=language,
                extractor=self._extractor,
                clinic_backend=self.backend,
                session_messages=msgs,
            )

        config = {"configurable": {"thread_id": session_id}}
        snapshot = self.graph.get_state(config)
        existing_history = list(self._history_by_session.get(session_id, []))
        has_interrupt = bool(
            snapshot and snapshot.tasks and any(t.interrupts for t in snapshot.tasks)
        )

        if has_interrupt:
            state = self.graph.invoke(Command(resume=user_text), config)
        else:
            state = self.graph.invoke(
                {
                    "session_id": session_id,
                    "channel": channel,
                    "language": language,
                    "user_text": user_text,
                    "history": existing_history,
                },
                config,
            )

        # Check if graph is paused at an interrupt waiting for confirmation
        new_snapshot = self.graph.get_state(config)
        if new_snapshot and new_snapshot.tasks:
            for task in new_snapshot.tasks:
                if task.interrupts:
                    raw_prompt = task.interrupts[0].value.get("prompt", "Please confirm.")
                    prompt = _clean_for_channel(raw_prompt, channel)
                    self._history_by_session[session_id] = (
                        existing_history
                        + [
                            {"role": "user", "content": user_text},
                            {"role": "assistant", "content": prompt},
                        ]
                    )[-8:]
                    return TurnResponse(
                        session_id=session_id,
                        channel=channel,
                        language=language,
                        reply_text=prompt,
                        pending_confirmation=True,
                        escalated=False,
                        intent=new_snapshot.values.get("intent"),
                    )

        reply = _clean_for_channel(state.get("final_reply", ""), channel)
        last_tool_res = state.get("last_tool_result") or {}
        receipt: dict[str, Any] | None = None
        if (
            state.get("intent") == "book_appointment"
            and last_tool_res.get("ok")
            and isinstance(last_tool_res.get("booking"), dict)
        ):
            b = last_tool_res["booking"]
            receipt = {
                "appointment_id": str(b.get("appointment_id") or ""),
                "patient_name": str(state.get("patient_name") or ""),
                "patient_phone": str(state.get("patient_phone") or ""),
                "doctor_name": "Dr. Meera Nair",
                "clinic_name": "CallDoc Demo Clinic",
                "date": str(b.get("date") or state.get("requested_date") or ""),
                "slot_time": str(b.get("slot_time") or ""),
                "status": str(b.get("status") or "confirmed"),
            }
        self._history_by_session[session_id] = (
            existing_history
            + [
                {"role": "user", "content": user_text},
                {"role": "assistant", "content": reply},
            ]
        )[-8:]
        return TurnResponse(
            session_id=session_id,
            channel=channel,
            language=language,
            reply_text=reply,
            pending_confirmation=False,
            escalated=bool(state.get("escalated", False)),
            intent=state.get("intent"),
            booking_receipt=receipt,
        )
