"""Tests for the server health check service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.models.base import AsyncBase
from inferna_server.models.node import Node
from inferna_server.services.health_service import HealthCheckService


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def engine():
    """Create an in-memory SQLite database with tables."""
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
async def db_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Return a session factory backed by the shared engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
def health_service(
    db_factory: async_sessionmaker[AsyncSession],
) -> HealthCheckService:
    """Return a ``HealthCheckService`` with aggressive timing for tests."""
    return HealthCheckService(
        db_factory=db_factory,
        node_timeout_seconds=1,     # 1-second timeout so tests are fast
        check_interval_seconds=999,  # never auto-fire; we call _check_nodes directly
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _insert_node(
    session: AsyncSession,
    node_id: str = "test-node-id",
    hostname: str = "test-node",
    status: str = "online",
    last_seen_at: datetime | None = None,
) -> Node:
    """Insert a ``Node`` record and return it."""
    if last_seen_at is None:
        last_seen_at = datetime.now(timezone.utc)

    node = Node(
        id=node_id,
        hostname=hostname,
        status=status,
        last_seen_at=last_seen_at,
    )
    session.add(node)
    await session.commit()
    return node


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestHealthCheckService:
    """Health check offline-detection logic."""

    @pytest.mark.asyncio
    async def test_does_not_mark_recent_nodes(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """Nodes with a recent ``last_seen_at`` are left online."""
        await _insert_node(
            db_session,
            last_seen_at=datetime.now(timezone.utc),
        )

        await health_service._check_nodes()

        result = await db_session.execute(
            select(Node).where(Node.id == "test-node-id")
        )
        node = result.scalar_one()
        assert node.status == "online"

    @pytest.mark.asyncio
    async def test_marks_stale_node_offline(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """Nodes whose ``last_seen_at`` exceeds the timeout are marked offline."""
        stale_time = datetime.now(timezone.utc) - timedelta(seconds=10)
        await _insert_node(
            db_session,
            last_seen_at=stale_time,
        )

        await health_service._check_nodes()

        result = await db_session.execute(
            select(Node).where(Node.id == "test-node-id")
        )
        node = result.scalar_one()
        assert node.status == "offline"

    @pytest.mark.asyncio
    async def test_ignores_already_offline_nodes(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """Nodes that are already offline are not re-processed."""
        stale_time = datetime.now(timezone.utc) - timedelta(seconds=10)
        await _insert_node(
            db_session,
            node_id="offline-node",
            hostname="offline-node",
            status="offline",
            last_seen_at=stale_time,
        )

        await health_service._check_nodes()

        result = await db_session.execute(
            select(Node).where(Node.id == "offline-node")
        )
        node = result.scalar_one()
        assert node.status == "offline"  # unchanged

    @pytest.mark.asyncio
    async def test_only_marks_stale_online_nodes(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """Only nodes with status 'online' and stale timestamp are marked offline."""
        now = datetime.now(timezone.utc)
        stale_time = now - timedelta(seconds=10)

        await _insert_node(db_session, node_id="fresh", hostname="fresh", last_seen_at=now)
        await _insert_node(db_session, node_id="stale", hostname="stale", last_seen_at=stale_time)
        await _insert_node(
            db_session,
            node_id="offline-stale",
            hostname="offline-stale",
            status="offline",
            last_seen_at=stale_time,
        )

        await health_service._check_nodes()

        # Fresh node stays online
        fresh = (await db_session.execute(select(Node).where(Node.id == "fresh"))).scalar_one()
        assert fresh.status == "online"

        # Stale online node marked offline
        stale = (await db_session.execute(select(Node).where(Node.id == "stale"))).scalar_one()
        assert stale.status == "offline"

        # Already-offline node stays unchanged
        off_stale = (
            await db_session.execute(select(Node).where(Node.id == "offline-stale"))
        ).scalar_one()
        assert off_stale.status == "offline"

    @pytest.mark.asyncio
    async def test_stop_sets_running_flag(
        self,
        health_service: HealthCheckService,
    ) -> None:
        """Calling ``stop()`` sets the internal running flag to False."""
        assert health_service._running is False
        health_service._running = True
        await health_service.stop()
        assert health_service._running is False
