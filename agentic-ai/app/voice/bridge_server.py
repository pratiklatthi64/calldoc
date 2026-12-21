"""Standalone HTTP bridge server exposing LiveExotelVoiceBridge across venvs."""

from __future__ import annotations

import base64
import json
import logging
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, urlparse

from app.observability import langsmith_status
from app.voice.live_pipeline import build_live_exotel_voice_bridge

logger = logging.getLogger("calldoc.voice.bridge")


class ExotelBridgeHandler(Protocol):
    """Protocol satisfied by LiveExotelVoiceBridge and test doubles."""

    def get_greeting_pcm(self) -> bytes: ...

    def handle_utterance_pcm(self, session_id: str, pcm_bytes: bytes) -> bytes: ...

    def handle_chat_turn(self, session_id: str, message: str) -> dict[str, Any]: ...


def load_repo_env(env_path: Path | None = None) -> None:
    """Load key=value pairs from repo-root .env without overwriting existing vars."""
    resolved = Path(__file__).resolve()
    default_env = (
        resolved.parents[3] / ".env"
        if len(resolved.parents) > 3
        else resolved.parents[-1] / ".env"
    )
    target = env_path or default_env
    if not target.is_file():
        return
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def create_bridge_server(
    host: str = "127.0.0.1",
    port: int = 8001,
    handler: ExotelBridgeHandler | None = None,
) -> ThreadingHTTPServer:
    """Create a multi-threaded HTTP JSON bridge around LiveExotelVoiceBridge."""
    if handler is None:
        load_repo_env()
        active_handler: ExotelBridgeHandler = build_live_exotel_voice_bridge()
    else:
        active_handler = handler

    class _BridgeRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            logger.info(format, *args)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "service": "calldoc-voice-bridge",
                        "langsmith": langsmith_status(),
                    },
                )
                return
            if parsed.path == "/voice/greeting":
                query = parse_qs(parsed.query)
                language_code = str(
                    (query.get("language_code") or ["en-IN"])[0] or "en-IN"
                )
                try:
                    details_fn = getattr(active_handler, "get_greeting_details", None)
                    if callable(details_fn):
                        try:
                            details = details_fn(language_code=language_code)
                        except TypeError:
                            details = details_fn()
                        greeting_pcm = details.get("pcm_bytes", b"")
                        payload = {
                            "pcm_b64": base64.b64encode(greeting_pcm).decode("ascii"),
                            "reply_text": details.get("reply_text", ""),
                        }
                    else:
                        try:
                            greeting_pcm = active_handler.get_greeting_pcm(
                                language_code=language_code
                            )
                        except TypeError:
                            greeting_pcm = active_handler.get_greeting_pcm()
                        payload = {
                            "pcm_b64": base64.b64encode(greeting_pcm).decode("ascii"),
                        }
                    self._send_json(HTTPStatus.OK, payload)
                except Exception as exc:
                    logger.exception("Failed to synthesize greeting PCM: %s", exc)
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"detail": "Voice greeting synthesis failed."},
                    )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"detail": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path == "/chat/turn":
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                    raw_body = self.rfile.read(content_length)
                    data = json.loads(raw_body.decode("utf-8"))
                    session_id = str(data.get("session_id") or "").strip()
                    message = str(data.get("message") or "").strip()
                    if not session_id or not message:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"detail": "session_id and message are required"},
                        )
                        return
                except Exception:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST, {"detail": "Invalid JSON payload"}
                    )
                    return

                try:
                    result = active_handler.handle_chat_turn(session_id, message)
                    self._send_json(HTTPStatus.OK, result)
                except Exception as exc:
                    logger.exception(
                        "Chat turn failed for session=%s: %s", session_id, exc
                    )
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"detail": "Chat turn processing failed."},
                    )
                return

            if self.path != "/voice/turn":
                self._send_json(HTTPStatus.NOT_FOUND, {"detail": "Not found"})
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(content_length)
                data = json.loads(raw_body.decode("utf-8"))
                session_id = str(data.get("session_id") or "").strip()
                pcm_b64 = data.get("pcm_b64")
                language_code = str(data.get("language_code") or "unknown").strip() or "unknown"
                sample_rate = 16000 if int(data.get("sample_rate") or 8000) >= 16000 else 8000
                if not session_id or not isinstance(pcm_b64, str):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"detail": "session_id and pcm_b64 are required"},
                    )
                    return
                pcm_bytes = base64.b64decode(pcm_b64)
            except Exception:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"detail": "Invalid JSON or base64 payload"}
                )
                return

            try:
                details_fn = getattr(active_handler, "handle_utterance_details", None)
                if callable(details_fn):
                    try:
                        details = details_fn(
                            session_id,
                            pcm_bytes,
                            language_code=language_code,
                            sample_rate=sample_rate,
                        )
                    except TypeError:
                        try:
                            details = details_fn(
                                session_id, pcm_bytes, language_code=language_code
                            )
                        except TypeError:
                            details = details_fn(session_id, pcm_bytes)
                    reply_pcm = details.get("pcm_bytes", b"")
                    payload = {
                        "pcm_b64": base64.b64encode(reply_pcm).decode("ascii"),
                        "transcript": details.get("transcript", ""),
                        "reply_text": details.get("reply_text", ""),
                        "language": details.get("language", ""),
                        "pending_confirmation": bool(
                            details.get("pending_confirmation", False)
                        ),
                        "escalated": bool(details.get("escalated", False)),
                        "booking_receipt": details.get("booking_receipt"),
                        "end_call": bool(details.get("end_call", False)),
                    }
                else:
                    reply_pcm = active_handler.handle_utterance_pcm(session_id, pcm_bytes)
                    payload = {
                        "pcm_b64": base64.b64encode(reply_pcm).decode("ascii"),
                    }
                self._send_json(HTTPStatus.OK, payload)
            except Exception as exc:
                logger.exception(
                    "Voice turn failed for session=%s: %s", session_id, exc
                )
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"detail": "Voice turn processing failed."},
                )

    return ThreadingHTTPServer((host, port), _BridgeRequestHandler)


def main() -> None:
    """Start the Sarvam + LangGraph voice bridge server."""
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    default_host = "0.0.0.0" if os.getenv("PORT") else "127.0.0.1"
    host = os.getenv("CALLDOC_VOICE_BRIDGE_HOST", default_host)
    port = int(os.getenv("CALLDOC_VOICE_BRIDGE_PORT") or os.getenv("PORT") or "8001")
    server = create_bridge_server(host=host, port=port)
    logger.info("CallDoc Voice Bridge listening on http://%s:%d", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
