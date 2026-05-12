import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from inferna_server.api.router import api_router
from inferna_server.config import settings
from inferna_server.database import init_db
from inferna_server.middleware.auth import AuthMiddleware
from inferna_server.middleware.errors import global_exception_handler
from inferna_server.middleware.logging import RequestLoggingMiddleware

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: startup creates tables + gRPC server,
    shutdown stops gRPC server + health check service."""
    logger.info("server_starting", host=settings.host, port=settings.port)
    await init_db()

    # ── gRPC server (control plane) ────────────────────────────────────
    from inferna_server.database import async_session
    from inferna_server.grpc_server.server import ClusterGrpcServer
    from inferna_server.services.event_bus import event_bus

    grpc_server = ClusterGrpcServer(
        config=settings,
        db_session_factory=async_session,
        event_bus=event_bus,
    )
    app.state.grpc_server = grpc_server
    try:
        await grpc_server.start()
    except Exception:
        logger.exception("gRPC server failed to start — continuing without it")
    # ───────────────────────────────────────────────────────────────────

    # ── Health-check background task ───────────────────────────────────
    from inferna_server.services.health_service import HealthCheckService

    health_service = HealthCheckService(
        db_factory=async_session,
        node_timeout_seconds=15,
        check_interval_seconds=5,
    )
    app.state.health_service = health_service
    health_task = asyncio.create_task(
        health_service.run(),
        name="health-check",
    )
    # ───────────────────────────────────────────────────────────────────

    yield

    # ── Shutdown health check ──────────────────────────────────────────
    try:
        await health_service.stop()
        health_task.cancel()
    except Exception:
        logger.exception("health service shutdown error")
    # ───────────────────────────────────────────────────────────────────

    # ── Shutdown gRPC server ───────────────────────────────────────────
    try:
        await grpc_server.stop()
    except Exception:
        logger.exception("gRPC server shutdown error")
    # ───────────────────────────────────────────────────────────────────

    logger.info("server_stopping")


def create_app() -> FastAPI:
    """Build and return the FastAPI application instance."""
    app = FastAPI(
        title="Inferna API",
        version="0.1.0",
        lifespan=lifespan,
    )

    # ── Exception handlers ──────────────────────────────────────────
    app.add_exception_handler(Exception, global_exception_handler)

    # ── CORS ─────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.cors_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── JWT authentication ──────────────────────────────────────────
    if settings.registration_token:
        logger.info(
            "auth_enabled_with_registration_token",
            registration_configured=True,
        )
    else:
        logger.warning("registration_token is empty — login disabled")
    app.add_middleware(AuthMiddleware)

    # ── Request logging (trace_id, duration) ────────────────────────
    app.add_middleware(RequestLoggingMiddleware)

    # ── Routes ──────────────────────────────────────────────────────
    app.include_router(api_router)

    return app


async def get_grpc_server(request: Request):
    """FastAPI dependency: retrieve the gRPC server instance from app state.

    Usage::

        @router.post("/deployments")
        async def create_deployment(
            grpc_server=Depends(get_grpc_server),
        ):
            ...
    """
    return request.app.state.grpc_server


app = create_app()
