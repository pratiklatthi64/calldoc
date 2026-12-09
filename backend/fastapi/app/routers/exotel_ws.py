"""Exotel Voicebot Applet bidirectional WebSocket endpoint (VOICE-03)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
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


async def _process_utterance(
    websocket: WebSocket,
    handler: ExotelVoiceHandler,
    session_id: str,
    utterance: bytes | None,
    stream_sid: str | None,
) -> None:
    if not utterance:
        return
    reply_pcm = await asyncio.to_thread(
        handler.handle_utterance_pcm, session_id, utterance
    )
    if reply_pcm:
        await _send_pcm_frames(websocket, reply_pcm, stream_sid)


@router.websocket("/ws/exotel")
async def exotel_voicebot_ws(websocket: WebSocket) -> None:
    """Handle bidirectional Exotel Voicebot Applet PCM streams."""
    await websocket.accept()
    handler = get_exotel_voice_handler()
    stream_sid: str | None = None
    session_id = "exotel-unknown"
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
                session_id = str(
                    start_meta.get("call_sid") or stream_sid or "exotel-session"
                )
                greeting_pcm = await asyncio.to_thread(handler.get_greeting_pcm)
                if greeting_pcm:
                    await _send_pcm_frames(websocket, greeting_pcm, stream_sid)
                continue

            if event == "media":
                payload_b64 = (data.get("media") or {}).get("payload", "")
                if payload_b64:
                    utterance = detector.feed(base64.b64decode(payload_b64))
                    await _process_utterance(
                        websocket, handler, session_id, utterance, stream_sid
                    )
                continue

            if event == "mark":
                await _process_utterance(
                    websocket, handler, session_id, detector.flush_on_mark(), stream_sid
                )
                continue

            if event == "stop":
                await _process_utterance(
                    websocket, handler, session_id, detector.flush_pending(), stream_sid
                )
                break
    except WebSocketDisconnect:
        logger.info("Exotel WebSocket disconnected for session=%s", session_id)
