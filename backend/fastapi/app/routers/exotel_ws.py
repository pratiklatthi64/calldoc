"""Exotel Voicebot Applet bidirectional WebSocket endpoint (VOICE-03)."""

from __future__ import annotations

import base64
import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.exotel_voice import (
    ExotelVoiceHandler,
    FallbackExotelVoiceHandler,
    chunk_pcm_for_exotel,
)

logger = logging.getLogger("calldoc.exotel.ws")

router = APIRouter(tags=["voice"])

# ~1.5s of 8kHz 16-bit mono PCM (16000 bytes/sec * 1.5s) triggers turn processing
_DEFAULT_FLUSH_BYTES = 24000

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


@router.websocket("/ws/exotel")
async def exotel_voicebot_ws(websocket: WebSocket) -> None:
    """Handle bidirectional Exotel Voicebot Applet PCM streams."""
    await websocket.accept()
    handler = get_exotel_voice_handler()
    stream_sid: str | None = None
    session_id = "exotel-unknown"
    audio_buffer = bytearray()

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
                greeting_pcm = handler.get_greeting_pcm()
                if greeting_pcm:
                    await _send_pcm_frames(websocket, greeting_pcm, stream_sid)
                continue

            if event == "media":
                payload_b64 = (data.get("media") or {}).get("payload", "")
                if payload_b64:
                    audio_buffer.extend(base64.b64decode(payload_b64))
                if len(audio_buffer) >= _DEFAULT_FLUSH_BYTES:
                    reply_pcm = handler.handle_utterance_pcm(
                        session_id, bytes(audio_buffer)
                    )
                    audio_buffer.clear()
                    if reply_pcm:
                        await _send_pcm_frames(websocket, reply_pcm, stream_sid)
                continue

            if event == "mark":
                if audio_buffer:
                    reply_pcm = handler.handle_utterance_pcm(
                        session_id, bytes(audio_buffer)
                    )
                    audio_buffer.clear()
                    if reply_pcm:
                        await _send_pcm_frames(websocket, reply_pcm, stream_sid)
                continue

            if event == "stop":
                if audio_buffer:
                    reply_pcm = handler.handle_utterance_pcm(
                        session_id, bytes(audio_buffer)
                    )
                    audio_buffer.clear()
                    if reply_pcm:
                        await _send_pcm_frames(websocket, reply_pcm, stream_sid)
                break
    except WebSocketDisconnect:
        logger.info("Exotel WebSocket disconnected for session=%s", session_id)
