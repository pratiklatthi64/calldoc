"""INT-02: End-to-end voice booking test across agentic-ai, FastAPI, C++ bridge, and Exotel WS."""

from __future__ import annotations

import base64
import json
import socket
import subprocess
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from tests.harness import (
    CLINIC_ID,
    DOCTOR_ID,
    InMemoryClinicStore,
    fastapi_app,
    mount_store_on_fastapi,
)
from app.routers.exotel_ws import (
    get_exotel_voice_handler,
    set_exotel_voice_handler,
)
from app.services.exotel_voice import FallbackExotelVoiceHandler

_REPO_ROOT = Path(__file__).resolve().parents[1]
_AGENTIC_DIR = _REPO_ROOT / "agentic-ai"
_AGENTIC_PYTHON = _AGENTIC_DIR / ".venv" / "Scripts" / "python.exe"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_int02_end_to_end_voice_booking_appears_in_dashboard_and_handles_failures() -> None:
    store = InMemoryClinicStore()
    mount_store_on_fastapi(store)
    port = _free_port()

    config = uvicorn.Config(fastapi_app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        # Wait briefly for uvicorn socket readiness
        for _ in range(50):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started

        driver_code = f"""
import json
from app.graph import ReceptionSessionRunner
from app.tools.fastapi_tools import FastApiClinicBackend
from app.voice.adapter import MockVoiceAdapter
from app.voice.session import VoiceSessionCoordinator

adapter = MockVoiceAdapter()
backend = FastApiClinicBackend(
    base_url="http://127.0.0.1:{port}",
    clinic_id="{CLINIC_ID}",
    doctor_id="{DOCTOR_ID}",
    agent_token="agent-int02-token",
)
runner = ReceptionSessionRunner(backend=backend)
coord = VoiceSessionCoordinator(voice_adapter=adapter, runner=runner, max_audio_retries=1)

# 1. Check availability over HTTP -> FastAPI -> C++ bridge
avail = coord.handle_audio_turn("int02-sess-1", b"Check availability for 2026-12-10")
assert "09:00 AM" in avail.reply_text, f"Unexpected avail reply: {{avail.reply_text}}"

# 2. Voice booking with confirmation pause & resume
t1 = coord.handle_audio_turn(
    "int02-sess-2",
    b"Book appointment on 2026-12-10 at 10:00 AM. My name is Asha Sharma, +910000043210",
)
assert t1.pending_confirmation is True
t2 = coord.handle_audio_turn("int02-sess-2", b"yes")
assert "confirmed" in t2.reply_text.lower()

# 3. Unclear speech + interruption checks
u1 = coord.handle_audio_turn("int02-sess-3", b"__UNCLEAR__")
assert u1.escalated is False
u2 = coord.handle_audio_turn("int02-sess-3", b"__UNCLEAR__")
assert u2.escalated is True

# 4. Backend unreachable / timeout check
bad_backend = FastApiClinicBackend(
    base_url="http://127.0.0.1:1",
    clinic_id="{CLINIC_ID}",
    doctor_id="{DOCTOR_ID}",
    agent_token="agent-int02-token",
    timeout_sec=0.2,
)
bad_res = bad_backend.check_availability.__wrapped__ if hasattr(bad_backend.check_availability, "__wrapped__") else None
from app.tools.mock_tools import AvailabilityInput
err_out = bad_backend.check_availability(AvailabilityInput(date="2026-12-10"))
assert err_out["ok"] is False

print("INT02_VOICE_PIPELINE_OK")
"""
        proc = subprocess.run(
            [str(_AGENTIC_PYTHON), "-c", driver_code],
            cwd=str(_AGENTIC_DIR),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"STDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}"
        assert "INT02_VOICE_PIPELINE_OK" in proc.stdout

        # Confirm the voice booking is visible in the Doctor Dashboard endpoint
        client = TestClient(fastapi_app)
        dash = client.get(
            "/api/v1/appointments",
            headers={
                "Authorization": "Bearer staff-demo",
                "X-Clinic-Id": CLINIC_ID,
            },
        )
        assert dash.status_code == 200
        rows = dash.json()["data"]
        assert len(rows) == 1
        assert rows[0]["bookingSource"] == "voice"
        assert rows[0]["status"] == "confirmed"
    finally:
        server.should_exit = True
        thread.join(timeout=3)
        fastapi_app.dependency_overrides.clear()


def test_int02_exotel_websocket_bridge_smoke() -> None:
    class _Handler:
        def get_greeting_pcm(self) -> bytes:
            return b"\x01" * 320

        def handle_utterance_pcm(self, _sid: str, _pcm: bytes) -> bytes:
            return b"\x02" * 3200

    prev = get_exotel_voice_handler()
    set_exotel_voice_handler(_Handler())
    try:
        client = TestClient(fastapi_app)
        with client.websocket_connect("/ws/exotel") as ws:
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "s-int02",
                        "start": {"call_sid": "c-int02"},
                    }
                )
            )
            greet = json.loads(ws.receive_text())
            assert len(base64.b64decode(greet["media"]["payload"])) == 320
            ws.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "media": {"payload": base64.b64encode(b"\x00" * 640).decode("ascii")},
                    }
                )
            )
            ws.send_text(json.dumps({"event": "mark"}))
            reply = json.loads(ws.receive_text())
            assert len(base64.b64decode(reply["media"]["payload"])) == 3200
            ws.send_text(json.dumps({"event": "stop"}))
    finally:
        set_exotel_voice_handler(prev if prev else FallbackExotelVoiceHandler())
