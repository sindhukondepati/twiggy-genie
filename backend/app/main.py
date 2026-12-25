import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from starlette.routing import Route

from app.agent.mcp_client import make_asgi_httpx_factory
from app.agent.orchestrator import AgentOrchestrator
from app.api.routes.agent import router as agent_router
from app.api.routes.auth import router as auth_router
from app.api.routes.cart import router as cart_router
from app.api.routes.eval import router as eval_router
from app.api.routes.health import router as health_router
from app.api.routes.orders import router as orders_router
from app.api.routes.profile import router as profile_router
from app.api.routes.restaurants import router as restaurants_router
from app.core.config import get_settings
from app.core.database import SessionLocal, check_database_connection
from app.mcp.server import create_mcp_server

logger = logging.getLogger(__name__)


def create_app(session_factory: Callable[[], Session] | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance with mounted `/mcp`."""
    settings = get_settings()
    settings.validate_jwt_secret()
    active_session_factory = session_factory or SessionLocal
    mcp_server, mcp_asgi_app = create_mcp_server(session_factory=active_session_factory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        """Verify database connectivity and run the MCP Streamable HTTP session manager."""
        try:
            check_database_connection()
            logger.info("Database connectivity check succeeded.")
        except Exception as exc:  # pragma: no cover - logged for runtime visibility
            logger.warning("Database connectivity check failed on startup: %s", exc)
        async with mcp_server.session_manager.run():
            yield

    application = FastAPI(
        title="Twiggy Genie API",
        version="0.1.0",
        lifespan=lifespan,
    )
    cors_origins = settings.get_cors_origins()
    if cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept", "Mcp-Session-Id"],
            expose_headers=["Mcp-Session-Id", "X-Error-Code"],
        )
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(profile_router)
    application.include_router(restaurants_router)
    application.include_router(cart_router)
    application.include_router(orders_router)
    application.include_router(agent_router)
    application.include_router(eval_router)
    application.router.routes.append(
        Route("/mcp", endpoint=mcp_asgi_app, methods=["GET", "POST", "DELETE"])
    )
    application.state.service_name = settings.service_name
    application.state.mcp_server = mcp_server
    application.state.agent_orchestrator = AgentOrchestrator(
        mcp_server_url=(
            "http://localhost:8000/mcp"
            if session_factory is not None
            else settings.mcp_server_url
        ),
        httpx_client_factory=(
            make_asgi_httpx_factory(application, base_url="http://localhost:8000")
            if session_factory is not None
            else None
        ),
    )
    return application


app = create_app()
