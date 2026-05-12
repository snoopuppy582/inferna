"""Tests for the server health check service."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from inferna_server.models.base import AsyncBase
from inferna_server.models.node import Node
from inferna_server.services.health_service import HealthCheckService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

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


class TestNodeTimeoutConfiguration:
    """Verify node timeout configuration."""

    @pytest.mark.asyncio
    async def test_custom_timeout_used(
        self,
        db_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """Custom timeout is used instead of the default."""
        svc = HealthCheckService(
            db_factory=db_factory,
            node_timeout_seconds=5,
            check_interval_seconds=999,
        )
        assert svc._timeout == 5

    @pytest.mark.asyncio
    async def test_default_timeout(
        self,
        db_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """Default timeout is used when not specified."""
        svc = HealthCheckService(
            db_factory=db_factory,
            check_interval_seconds=999,
        )
        assert svc._timeout > 0


class TestHealthServiceEdgeCases:
    """Edge case tests for health check service."""

    @pytest.mark.asyncio
    async def test_no_nodes_does_not_error(
        self,
        health_service: HealthCheckService,
    ) -> None:
        """_check_nodes does not error when no nodes exist."""
        # Should not raise
        await health_service._check_nodes()

    @pytest.mark.asyncio
    async def test_node_with_null_last_seen(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """A node with null last_seen_at is not marked offline."""
        await _insert_node(
            db_session,
            last_seen_at=None,  # type: ignore[arg-type]
        )
        await health_service._check_nodes()

        result = await db_session.execute(
            select(Node).where(Node.id == "test-node-id")
        )
        node = result.scalar_one()
        assert node.status == "online"

    @pytest.mark.asyncio
    async def test_check_nodes_ignores_multiple_online_nodes(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """Multiple recent online nodes all stay online."""
        now = datetime.now(timezone.utc)
        for i in range(3):
            await _insert_node(
                db_session,
                node_id=f"online-node-{i}",
                hostname=f"online-node-{i}",
                status="online",
                last_seen_at=now,
            )

        await health_service._check_nodes()

        for i in range(3):
            result = await db_session.execute(
                select(Node).where(Node.id == f"online-node-{i}")
            )
            node = result.scalar_one()
            assert node.status == "online"

    @pytest.mark.asyncio
    async def test_check_nodes_marks_multiple_stale(
        self,
        db_session: AsyncSession,
        health_service: HealthCheckService,
    ) -> None:
        """Multiple stale online nodes are all marked offline."""
        stale = datetime.now(timezone.utc) - timedelta(seconds=10)
        for i in range(3):
            await _insert_node(
                db_session,
                node_id=f"stale-node-{i}",
                hostname=f"stale-node-{i}",
                status="online",
                last_seen_at=stale,
            )

        await health_service._check_nodes()

        for i in range(3):
            result = await db_session.execute(
                select(Node).where(Node.id == f"stale-node-{i}")
            )
            node = result.scalar_one()
            assert node.status == "offline"
