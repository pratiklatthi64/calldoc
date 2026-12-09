"""Minimal FastAPI application entry point (API-01)."""

from fastapi import Depends, FastAPI

from app.config import Settings, get_settings
from app.errors import register_exception_handlers
from app.logging_config import configure_logging
from app.routers.appointments import router as appointments_router
from app.routers.availability import router as availability_router


def create_app() -> FastAPI:
    """Create and configure the CallDoc FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
    )
    register_exception_handlers(application)
    application.include_router(availability_router)
    application.include_router(appointments_router)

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
