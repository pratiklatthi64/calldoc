"""LangGraph StateGraph receptionist workflow (AI-03)."""

from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.guardrails import run_safety_precheck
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

_CONFIRM_YES = {"yes", "y", "confirm", "confirmed", "sure", "ok", "okay", "please"}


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
        extracted = intent_extractor.extract(
            state.get("user_text", ""), state.get("intent")
        )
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
            if state.get("clarification_count", 0) >= 2:
                return "staff_handoff"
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
        if not intent:
            reply = (
                "Hello! I am the clinic's automated AI receptionist. "
                "I can check doctor availability, book, reschedule, or cancel an appointment, "
                "or share basic clinic info. How can I help you today?"
            )
            return {"clarification_count": count, "final_reply": reply}

        missing = _missing_fields_for_intent(state)
        if state.get("confirmed") is False:
            reply = (
                "No problem, I have not made any changes. "
                "Please tell me the updated date, time slot, or details you prefer."
            )
            return {"clarification_count": count, "confirmed": None, "final_reply": reply}

        fields_text = ", ".join(missing)
        reply = f"To help with that, please share your {fields_text}."
        return {"clarification_count": count, "final_reply": reply}

    def confirm_action(state: ReceptionState) -> dict[str, Any]:
        intent = state.get("intent")
        date = state.get("requested_date")
        slot = (state.get("selected_slot") or {}).get("time", "")
        name = state.get("patient_name") or "you"

        if intent == "book_appointment":
            prompt = (
                f"Just to confirm, should I book an appointment for {name} on {date} at {slot}? "
                "Please reply yes to confirm or no to cancel."
            )
        elif intent == "cancel_appointment":
            prompt = (
                f"Just to confirm, should I cancel your appointment on {date}? "
                "Please reply yes to confirm or no to keep it."
            )
        else:
            prompt = (
                f"Just to confirm, should I reschedule your appointment on {date} to {slot}? "
                "Please reply yes to confirm or no to cancel."
            )

        decision = str(interrupt({"prompt": prompt, "intent": intent})).strip().lower()
        is_confirmed = any(word in decision.split() for word in _CONFIRM_YES)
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
                ClinicInfoInput(query=state.get("user_text", ""))
            )
        else:
            result = {"ok": False, "message": "Unsupported action."}
        return {"last_tool_result": result, "confirmed": None}

    def staff_handoff(state: ReceptionState) -> dict[str, Any]:
        block = state.get("safety_block")
        if block == "emergency":
            reply = (
                "This sounds like a medical emergency. Please call your local emergency number "
                "such as 112 immediately or go to the nearest emergency room. "
                "I am also alerting our clinic staff right now."
            )
        elif block == "clinical":
            reply = (
                "I am an automated receptionist, so I cannot give medical advice or prescribe medicines. "
                "I can connect you with our clinic staff or help book a doctor appointment."
            )
        else:
            reply = (
                "Let me connect you with our clinic staff so they can assist you directly."
            )
        return {
            "escalated": True,
            "escalation_reason": state.get("escalation_reason") or "staff_requested",
            "final_reply": reply,
        }

    def respond(state: ReceptionState) -> dict[str, Any]:
        if state.get("safety_block") == "injection":
            return {
                "final_reply": (
                    "I can only help with clinic appointment scheduling and basic clinic information."
                )
            }

        result = state.get("last_tool_result") or {}
        intent = state.get("intent")

        if not result.get("ok"):
            msg = result.get("message") or "I could not complete that request right now."
            return {"final_reply": f"{msg} Would you like to try another slot or speak with staff?"}

        if intent == "check_availability":
            slots = ", ".join(result.get("slots", []))
            return {
                "final_reply": f"Available slots on {result['date']} are {slots}. Which time works for you?"
            }
        if intent == "book_appointment":
            booking = result["booking"]
            return {
                "final_reply": (
                    f"Your appointment is confirmed for {booking['date']} at {booking['slot_time']}."
                )
            }
        if intent == "cancel_appointment":
            return {
                "final_reply": f"Your appointment on {result['date']} has been cancelled."
            }
        if intent == "reschedule_appointment":
            return {
                "final_reply": (
                    f"Your appointment has been rescheduled to {result['date']} at {result['new_slot_time']}."
                )
            }
        if intent == "clinic_info":
            return {"final_reply": result.get("answer", "")}

        return {"final_reply": "How else can I help you today?"}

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
        self.graph = build_reception_graph(backend=self.backend, extractor=extractor)

    def handle_turn(
        self,
        session_id: str,
        user_text: str,
        channel: Literal["web", "voice"] = "voice",
        language: str = "en-IN",
    ) -> TurnResponse:
        config = {"configurable": {"thread_id": session_id}}
        snapshot = self.graph.get_state(config)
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
                },
                config,
            )

        # Check if graph is paused at an interrupt waiting for confirmation
        new_snapshot = self.graph.get_state(config)
        if new_snapshot and new_snapshot.tasks:
            for task in new_snapshot.tasks:
                if task.interrupts:
                    prompt = task.interrupts[0].value.get("prompt", "Please confirm.")
                    return TurnResponse(
                        session_id=session_id,
                        channel=channel,
                        language=language,
                        reply_text=prompt,
                        pending_confirmation=True,
                        escalated=False,
                        intent=new_snapshot.values.get("intent"),
                    )

        return TurnResponse(
            session_id=session_id,
            channel=channel,
            language=language,
            reply_text=state.get("final_reply", ""),
            pending_confirmation=False,
            escalated=bool(state.get("escalated", False)),
            intent=state.get("intent"),
        )
