"""Tests for the FastAPI skeleton (API-01)."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "calldoc-fastapi"
    assert "environment" in data


def test_not_found_uses_standard_error_envelope() -> None:
    response = client.get("/non-existent-route")
    assert response.status_code == 404
    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "NOT_FOUND"
    assert isinstance(data["error"]["message"], str)


def test_cors_allows_alternate_local_vite_ports_in_development() -> None:
    preflight = client.options(
        "/api/v1/appointments",
        headers={
            "Origin": "http://localhost:5174",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization,X-Clinic-Id",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5174"


def test_cors_allows_x_api_key_for_sarvam_proxy() -> None:
    preflight = client.options(
        "/api/v1/sarvam-proxy/config",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-api-key",
        },
    )
    assert preflight.status_code == 200
    assert "x-api-key" in (preflight.headers.get("access-control-allow-headers") or "").lower()


def test_settings_parses_comma_separated_cors_origins() -> None:
    from app.config import Settings

    cfg = Settings(
        cors_origins="https://calldoc.vercel.app/, http://localhost:5173/",
        _env_file=None,
    )
    assert cfg.cors_origins == ["https://calldoc.vercel.app", "http://localhost:5173"]


def test_service_url_normalization_supports_render_hosts() -> None:
    from app.services.exotel_voice import _normalize_service_url

    assert _normalize_service_url("calldoc-voice-bridge.onrender.com/") == "https://calldoc-voice-bridge.onrender.com"
    assert _normalize_service_url("voice-bridge:8001") == "http://voice-bridge:8001"
    assert _normalize_service_url("https://api.example.com/") == "https://api.example.com"
