"""Application configuration loaded from environment variables."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve repository root .env safely whether running from repo or /app in Docker
_CONFIG_FILE = Path(__file__).resolve()
_REPO_ROOT_ENV = (
    _CONFIG_FILE.parents[3] / ".env"
    if len(_CONFIG_FILE.parents) > 3
    else _CONFIG_FILE.parents[-1] / ".env"
)


class Settings(BaseSettings):
    """Runtime settings for the CallDoc FastAPI backend."""

    app_name: str = "CallDoc API"
    environment: str = "development"
    log_level: str = "INFO"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    cors_origin_regex: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            return [item.strip().rstrip("/") for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        return value

    # Optional at skeleton stage (API-01); required in API-03+ when connecting Supabase
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_secret_key: str | None = None
    database_url: str | None = None

    # Email notifications (NOTIFY-01 — server-side only)
    resend_api_key: str | None = None
    resend_from_email: str = "CallDoc Clinic <onboarding@resend.dev>"
    clinic_notification_email: str | None = None

    # Exotel -> agentic-ai voice bridge (VOICE-03 live wiring)
    voice_bridge_url: str | None = None

    # Sarvam Samvaad inbuilt Voice AI custom tools, runtime proxy & post-call webhook
    sarvam_tools_secret: str | None = None
    sarvam_webhook_secret: str | None = None
    sarvam_samvaad_api_key: str | None = None
    sarvam_org_id: str | None = None
    sarvam_workspace_id: str | None = None
    sarvam_app_id: str | None = "Conversatio-8eea4363-2ed3"

    model_config = SettingsConfigDict(
        env_file=str(_REPO_ROOT_ENV),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
