"""Shared test fixtures for server integration tests.

Provides reusable fixtures for database setup, FastAPI client creation,
seed data, and mock gRPC infrastructure.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, AsyncGenerator
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.models.base import AsyncBase
from inferna_server.models.node import Node

# =========================================================================
# Database fixtures
# =========================================================================


@pytest_asyncio.fixture
async def engine() -> AsyncGenerator[AsyncEngine, None]:
    """Create an in-memory SQLite database with all tables."""
    eng = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db_session(engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """Provide a database session backed by the shared engine."""
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def db_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Return a session factory backed by the shared engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


# =========================================================================
# Seed data fixtures
# =========================================================================


@pytest_asyncio.fixture
async def seeded_node(db_session: AsyncSession) -> dict[str, str]:
    """Insert a single online node and return its id."""
    node = Node(
        hostname="test-node-01",
        ip="192.168.1.10",
        status="online",
        last_seen_at=datetime.now(timezone.utc),
    )
    db_session.add(node)
    await db_session.commit()
    await db_session.refresh(node)
    return {"node_id": str(node.id)}


@pytest_asyncio.fixture
async def seeded_offline_node(db_session: AsyncSession) -> dict[str, str]:
    """Insert an offline node."""
    node = Node(
        hostname="offline-node",
        ip="192.168.1.99",
        status="offline",
    )
    db_session.add(node)
    await db_session.commit()
    await db_session.refresh(node)
    return {"node_id": str(node.id)}


# =========================================================================
# Mock gRPC server
# =========================================================================


class MockGrpcServer:
    """A minimal mock gRPC server stub that records commands."""

    def __init__(self) -> None:
        self.commands: list[tuple[str, str, str]] = []

    def queue_command(self, node_id: str, command_type: str, payload: str = "") -> None:
        self.commands.append((node_id, command_type, payload))


# =========================================================================
# API app and client fixtures
# =========================================================================


@pytest_asyncio.fixture
async def app(
    engine: AsyncEngine,
    db_session: AsyncSession,
) -> FastAPI:
    """Build a FastAPI application wired to the test database.

    Uses the full router set so tests exercise real URL resolution but
    without the lifespan (which would try to start gRPC and health check).
    The DB dependency is overridden to use the test session.
    """
    from inferna_server.api.router import api_router
    from inferna_server.database import get_db as _orig_get_db

    mock_grpc = MockGrpcServer()

    test_app = FastAPI()
    test_app.state.grpc_server = mock_grpc
    test_app.include_router(api_router)

    # Override the DB dependency
    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    test_app.dependency_overrides[_orig_get_db] = _override_get_db

    return test_app


@pytest_asyncio.fixture
async def async_client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    """Provide an ``httpx.AsyncClient`` wired to the test app via ASGITransport."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
