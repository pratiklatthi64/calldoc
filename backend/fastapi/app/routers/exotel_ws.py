"""Exotel Voicebot Applet bidirectional WebSocket endpoint (VOICE-03)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.exotel_voice import (
    ExotelVoiceHandler,
    FallbackExotelVoiceHandler,
    UtteranceEndpointDetector,
    chunk_pcm_for_exotel,
)

logger = logging.getLogger("calldoc.exotel.ws")

router = APIRouter(tags=["voice"])

_VOICE_HANDLER: ExotelVoiceHandler = FallbackExotelVoiceHandler()


def set_exotel_voice_handler(handler: ExotelVoiceHandler) -> None:
    """Configure or override the Exotel voice handler (used at startup or in tests)."""
    global _VOICE_HANDLER
    _VOICE_HANDLER = handler


def get_exotel_voice_handler() -> ExotelVoiceHandler:
    return _VOICE_HANDLER


async def _send_pcm_frames(
    websocket: WebSocket, pcm_bytes: bytes, stream_sid: str | None
) -> None:
    for chunk in chunk_pcm_for_exotel(pcm_bytes):
        msg: dict[str, Any] = {
            "event": "media",
            "media": {"payload": base64.b64encode(chunk).decode("ascii")},
        }
        if stream_sid:
            msg["stream_sid"] = stream_sid
        await websocket.send_text(json.dumps(msg))


async def _send_transcript(
    websocket: WebSocket,
    *,
    role: str,
    text: str,
    pending_confirmation: bool = False,
    escalated: bool = False,
) -> None:
    if not text:
        return
    await websocket.send_text(
        json.dumps(
            {
                "event": "transcript",
                "role": role,
                "text": text,
                "pending_confirmation": pending_confirmation,
                "escalated": escalated,
            }
        )
    )


async def _send_status(
    websocket: WebSocket,
    *,
    enabled: bool,
    status: str,
    stage: str | None = None,
    latency_ms: float | None = None,
) -> None:
    if not enabled:
        return
    payload: dict[str, Any] = {"event": "status", "status": status}
    if stage:
        payload["stage"] = stage
    if latency_ms is not None:
        payload["latency_ms"] = latency_ms
    await websocket.send_text(json.dumps(payload))


async def _process_utterance(
    websocket: WebSocket,
    handler: ExotelVoiceHandler,
    session_id: str,
    utterance: bytes | None,
    stream_sid: str | None,
    emit_transcripts: bool = False,
    emit_status: bool = False,
    language_code: str = "unknown",
    sample_rate: int = 8000,
) -> bool:
    """Process one complete utterance; return True if agent ended the call."""
    if not utterance:
        return False
    started_at = time.perf_counter()
    await _send_status(
        websocket, enabled=emit_status, status="thinking", stage="transcribing"
    )
    should_end = False
    details_fn = getattr(handler, "handle_utterance_details", None)
    if emit_transcripts and callable(details_fn):
        try:
            details = await asyncio.to_thread(
                details_fn,
                session_id,
                utterance,
                language_code=language_code,
                sample_rate=sample_rate,
            )
        except TypeError:
            try:
                details = await asyncio.to_thread(
                    details_fn, session_id, utterance, language_code=language_code
                )
            except TypeError:
                details = await asyncio.to_thread(details_fn, session_id, utterance)
        reply_pcm = bytes(details.get("pcm_bytes") or b"")
        await _send_transcript(
            websocket,
            role="user",
            text=str(details.get("transcript") or ""),
        )
        await _send_transcript(
            websocket,
            role="assistant",
            text=str(details.get("reply_text") or ""),
            pending_confirmation=bool(details.get("pending_confirmation", False)),
            escalated=bool(details.get("escalated", False)),
        )
        receipt = details.get("booking_receipt")
        if isinstance(receipt, dict):
            await websocket.send_text(
                json.dumps({"event": "booking_receipt", "receipt": receipt})
            )
        should_end = bool(details.get("end_call", False))
    else:
        reply_pcm = await asyncio.to_thread(
            handler.handle_utterance_pcm, session_id, utterance
        )
    latency_ms = round((time.perf_counter() - started_at) * 1000.0, 1)
    if reply_pcm:
        await _send_pcm_frames(websocket, reply_pcm, stream_sid)
    await _send_status(
        websocket,
        enabled=emit_status,
        status="speaking" if reply_pcm else "listening",
        latency_ms=latency_ms,
    )
    if should_end and emit_transcripts:
        await websocket.send_text(
            json.dumps({"event": "call_ended", "reason": "agent_completed"})
        )
    return should_end


@router.websocket("/ws/exotel")
async def exotel_voicebot_ws(websocket: WebSocket) -> None:
    """Handle bidirectional Exotel Voicebot Applet PCM streams."""
    await websocket.accept()
    handler = get_exotel_voice_handler()
    stream_sid: str | None = None
    session_id = "exotel-unknown"
    emit_transcripts = False
    emit_status = False
    language_code = "unknown"
    sample_rate = 8000
    detector = UtteranceEndpointDetector()

    try:
        while True:
            raw_text = await websocket.receive_text()
            data = json.loads(raw_text)
            event = data.get("event")

            if event == "connected":
                continue

            if event == "start":
                start_meta = data.get("start") or {}
                stream_sid = data.get("stream_sid") or start_meta.get("stream_sid")
                emit_transcripts = bool(start_meta.get("emit_transcripts", False))
                emit_status = bool(start_meta.get("emit_status", False))
                raw_rate = int(start_meta.get("sample_rate") or 8000)
                sample_rate = 16000 if raw_rate >= 16000 else 8000
                rate_scale = sample_rate // 8000
                detector.min_speech_bytes = 3200 * rate_scale
                detector.max_utterance_bytes = 320000 * rate_scale
                detector.preroll_bytes = 3200 * rate_scale
                if "noise_suppress" in start_meta:
                    detector.enable_noise_suppression = bool(start_meta["noise_suppress"])
                elif emit_transcripts and sample_rate == 16000:
                    # Avoid double-filtering when browser WebRTC + AdaptiveNoiseGate cleans 16 kHz audio
                    detector.enable_noise_suppression = False
                silence_flush_ms = start_meta.get("silence_flush_ms")
                if silence_flush_ms is not None:
                    detector.silence_flush_bytes = max(
                        3200 * rate_scale,
                        int(float(silence_flush_ms) * 16 * rate_scale),
                    )
                elif emit_transcripts:
                    detector.silence_flush_bytes = 35200 * rate_scale  # 2200 ms pause
                language_code = str(start_meta.get("language_code") or "unknown").strip() or "unknown"
                session_id = str(
                    start_meta.get("call_sid") or stream_sid or "exotel-session"
                )
                details_fn = getattr(handler, "get_greeting_details", None)
                if emit_transcripts and callable(details_fn):
                    try:
                        details = await asyncio.to_thread(
                            details_fn, language_code=language_code
                        )
                    except TypeError:
                        details = await asyncio.to_thread(details_fn)
                    greeting_pcm = bytes(details.get("pcm_bytes") or b"")
                    greeting_text = str(details.get("reply_text") or "")
                    await _send_transcript(
                        websocket, role="assistant", text=greeting_text
                    )
                else:
                    greeting_pcm = await asyncio.to_thread(handler.get_greeting_pcm)
                if greeting_pcm:
                    await _send_pcm_frames(websocket, greeting_pcm, stream_sid)
                await _send_status(websocket, enabled=emit_status, status="listening")
                continue

            if event == "media":
                payload_b64 = (data.get("media") or {}).get("payload", "")
                if payload_b64:
                    utterance = detector.feed(base64.b64decode(payload_b64))
                    ended = await _process_utterance(
                        websocket,
                        handler,
                        session_id,
                        utterance,
                        stream_sid,
                        emit_transcripts=emit_transcripts,
                        emit_status=emit_status,
                        language_code=language_code,
                        sample_rate=sample_rate,
                    )
                    if ended:
                        break
                continue

            if event == "mark":
                ended = await _process_utterance(
                    websocket,
                    handler,
                    session_id,
                    detector.flush_on_mark(),
                    stream_sid,
                    emit_transcripts=emit_transcripts,
                    emit_status=emit_status,
                    language_code=language_code,
                    sample_rate=sample_rate,
                )
                if ended:
                    break
                continue

            if event == "stop":
                ended = await _process_utterance(
                    websocket,
                    handler,
                    session_id,
                    detector.flush_pending(),
                    stream_sid,
                    emit_transcripts=emit_transcripts,
                    emit_status=emit_status,
                    language_code=language_code,
                    sample_rate=sample_rate,
                )
                break

            if event == "text_turn":
                typed_text = str(data.get("text") or "").strip()
                if typed_text:
                    t0 = time.perf_counter()
                    await _send_status(
                        websocket, enabled=emit_status, status="thinking", stage="reasoning"
                    )
                    chat_res = await asyncio.to_thread(
                        handler.handle_chat_turn, session_id, typed_text
                    )
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                    await _send_transcript(websocket, role="user", text=typed_text)
                    await _send_transcript(
                        websocket,
                        role="assistant",
                        text=str(chat_res.get("reply_text") or ""),
                        pending_confirmation=bool(chat_res.get("pending_confirmation", False)),
                        escalated=bool(chat_res.get("escalated", False)),
                    )
                    receipt = chat_res.get("booking_receipt")
                    if isinstance(receipt, dict):
                        await websocket.send_text(
                            json.dumps({"event": "booking_receipt", "receipt": receipt})
                        )
                    await _send_status(
                        websocket,
                        enabled=emit_status,
                        status="listening",
                        latency_ms=latency_ms,
                    )
                    if chat_res.get("end_call"):
                        await websocket.send_text(
                            json.dumps({"event": "call_ended", "reason": "agent_completed"})
                        )
                        break
                continue
    except WebSocketDisconnect:
        logger.info("Exotel WebSocket disconnected for session=%s", session_id)
