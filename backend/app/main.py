import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.health import router as health_router
from app.core.config import get_settings
from app.core.database import check_database_connection

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Verify database connectivity on startup without crashing offline startup."""
    try:
        check_database_connection()
        logger.info("Database connectivity check succeeded.")
    except Exception as exc:  # pragma: no cover - logged for runtime visibility
        logger.warning("Database connectivity check failed on startup: %s", exc)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    application = FastAPI(
        title="Twiggy Genie API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.include_router(health_router)
    application.state.service_name = settings.service_name
    return application


app = create_app()
