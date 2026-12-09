"""Minimal FastAPI application entry point (API-01)."""

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.errors import register_exception_handlers
from app.logging_config import configure_logging
from app.routers.appointments import router as appointments_router
from app.routers.availability import router as availability_router
from app.routers.clinic import router as clinic_router
from app.routers.exotel_ws import (
    router as exotel_ws_router,
    set_exotel_voice_handler,
)
from app.services.exotel_voice import HttpExotelVoiceHandler


def _configure_voice_handler(settings: Settings) -> None:
    """Wire live Exotel voice bridge handler when VOICE_BRIDGE_URL is configured."""
    if settings.voice_bridge_url:
        set_exotel_voice_handler(HttpExotelVoiceHandler(settings.voice_bridge_url))


def create_app() -> FastAPI:
    """Create and configure the CallDoc FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)
    _configure_voice_handler(settings)

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Clinic-Id"],
    )
    register_exception_handlers(application)
    application.include_router(clinic_router)
    application.include_router(availability_router)
    application.include_router(appointments_router)
    application.include_router(exotel_ws_router)

    @application.get("/health", tags=["system"])
    def health_check(cfg: Settings = Depends(get_settings)) -> dict[str, str]:
        """Return service health status without exposing secrets."""
        return {
            "status": "ok",
            "service": "calldoc-fastapi",
            "environment": cfg.environment,
        }

    return application


app = create_app()
