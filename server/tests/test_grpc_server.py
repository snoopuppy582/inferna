"""Tests for the gRPC control plane server.

Covers :class:`~inferna_server.grpc_server.server.ClusterGrpcServer` and
its :class:`~inferna_server.grpc_server.server.ControlPlaneServiceImpl`.

Uses an in-memory ``grpc.aio.server`` with the real service implementation
but a throw-away database so no external infrastructure is required.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import grpc
import pytest
import pytest_asyncio
from grpc import aio as grpc_aio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.config import Settings
from inferna_server.grpc_server.server import (
    ControlPlaneServiceImpl,
)
from inferna_server.models.base import AsyncBase
from inferna_server.models.node import Node
from inferna_server.proto.cluster_pb2 import (
    GPUInfo,
    HeartbeatRequest,
    MetricSnapshot,
    NodeInfo,
    RegisterRequest,
    RegisterResponse,
)
from inferna_server.proto.cluster_pb2_grpc import (
    ControlPlaneStub,
    add_ControlPlaneServicer_to_server,
)
from inferna_server.services.event_bus import EventBus


# =========================================================================
# Helper: build a mock gRPC context
# =========================================================================


def _mock_context() -> MagicMock:
    """Create a mock ``grpc.aio.ServicerContext``.

    The real server calls ``context.abort()`` on invalid tokens, which
    raises an error.  Our mock simulates this by raising ``AioRpcError``.
    """
    ctx = MagicMock()

    async def _abort(_code: grpc.StatusCode, _details: str) -> None:
        raise grpc.aio.AioRpcError(
            _code,
            initial_metadata=MagicMock(),
            trailing_metadata=MagicMock(),
            details=_details,
        )

    ctx.abort = _abort
    return ctx

# =========================================================================
# Fixtures
# =========================================================================


@pytest_asyncio.fixture
async def engine() -> AsyncGenerator[AsyncEngine, None]:
    """In-memory SQLite with all tables."""
    eng = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Session factory backed by the test engine."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
def config() -> Settings:
    """Test settings with a known registration token."""
    return Settings(registration_token="test-token-42")


@pytest.fixture
def event_bus() -> EventBus:
    """A fresh event bus per test."""
    return EventBus()


@pytest_asyncio.fixture
async def service_impl(
    config: Settings,
    db_factory: async_sessionmaker[AsyncSession],
    event_bus: EventBus,
) -> ControlPlaneServiceImpl:
    """Build the service implementation directly (no gRPC server wrapper)."""
    return ControlPlaneServiceImpl(
        config=config,
        db_factory=db_factory,
        command_queues=defaultdict(deque),
        log_buffers=defaultdict(deque),
        event_bus=event_bus,
    )


@pytest_asyncio.fixture
async def grpc_server_and_stub(
    config: Settings,
    db_factory: async_sessionmaker[AsyncSession],
    event_bus: EventBus,
) -> AsyncGenerator[tuple[grpc_aio.Server, ControlPlaneStub], None]:
    """A standalone gRPC server + stub on a random port."""
    server = grpc_aio.server()

    # Register the real service implementation
    impl = ControlPlaneServiceImpl(
        config=config,
        db_factory=db_factory,
        command_queues=defaultdict(deque),
        log_buffers=defaultdict(deque),
        event_bus=event_bus,
    )
    add_ControlPlaneServicer_to_server(impl, server)

    # Bind to a random port
    port = server.add_insecure_port("0.0.0.0:0")
    assert port > 0, "gRPC server failed to bind to a port"
    await server.start()

    channel = grpc_aio.insecure_channel(f"localhost:{port}")
    stub = ControlPlaneStub(channel)

    yield server, stub

    await channel.close()
    await server.stop(grace=1)


# =========================================================================
# Tests — ControlPlaneServiceImpl directly (unit-style)
# =========================================================================


class TestRegisterDirect:
    """Unit-style tests calling the service implementation directly."""

    async def test_register_with_valid_token(
        self,
        service_impl: ControlPlaneServiceImpl,
    ) -> None:
        """A valid registration token should return ``accepted=True``."""
        request = RegisterRequest(
            registration_token="test-token-42",
            node_info=NodeInfo(hostname="test-node"),
        )

        responses: list[RegisterResponse] = []
        async for resp in service_impl.Register(request, _mock_context()):
            responses.append(resp)

        assert len(responses) == 1
        assert responses[0].accepted is True
        assert responses[0].node_id != ""

    async def test_register_with_invalid_token(
        self,
        service_impl: ControlPlaneServiceImpl,
    ) -> None:
        """An invalid token should raise ``AioRpcError``."""
        request = RegisterRequest(registration_token="wrong-token")

        with pytest.raises(grpc.aio.AioRpcError):
            async for _ in service_impl.Register(request, _mock_context()):
                pass  # pragma: no cover

    async def test_register_persists_node(
        self,
        service_impl: ControlPlaneServiceImpl,
        db_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """After successful registration the node should exist in the DB."""
        request = RegisterRequest(
            registration_token="test-token-42",
            node_info=NodeInfo(hostname="persist-node"),
        )

        async for _ in service_impl.Register(request, _mock_context()):
            pass

        async with db_factory() as session:
            result = await session.execute(select(Node))
            nodes = result.scalars().all()
            assert len(nodes) >= 1

    async def test_register_sets_node_attributes(
        self,
        service_impl: ControlPlaneServiceImpl,
        db_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """Registered node should have hostname and status set."""
        request = RegisterRequest(
            registration_token="test-token-42",
            node_info=NodeInfo(hostname="attr-node"),
        )

        async for _ in service_impl.Register(request, _mock_context()):
            pass

        async with db_factory() as session:
            result = await session.execute(select(Node))
            node = result.scalars().first()
            assert node is not None
            assert node.status == "online"
            assert node.hostname == "attr-node"


class TestHeartbeatDirect:
    """Unit-style tests for the heartbeat handler."""

    async def test_heartbeat_accepted(
        self,
        service_impl: ControlPlaneServiceImpl,
    ) -> None:
        """Heartbeat for an unknown node should still be accepted."""
        request = HeartbeatRequest(node_id="unknown-node")
        response = await service_impl.Heartbeat(request, None)  # type: ignore[arg-type]
        assert response.received is True

    async def test_heartbeat_updates_last_seen(
        self,
        service_impl: ControlPlaneServiceImpl,
        db_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """Heartbeat should update ``last_seen_at`` on the node."""
        # Register first
        reg_request = RegisterRequest(registration_token="test-token-42")
        node_id: str | None = None
        async for resp in service_impl.Register(reg_request, None):  # type: ignore[arg-type]
            node_id = resp.node_id

        assert node_id is not None, "registration should return a node_id"

        # Send heartbeat
        hb_request = HeartbeatRequest(node_id=node_id)
        await service_impl.Heartbeat(hb_request, None)  # type: ignore[arg-type]

        # Verify last_seen_at is set
        async with db_factory() as session:
            result = await session.execute(select(Node).where(Node.id == node_id))
            node = result.scalar_one()
            assert node.last_seen_at is not None


# =========================================================================
# Tests — via gRPC stub (integration-style)
# =========================================================================


class TestRegisterViaStub:
    """Integration-style tests through the actual gRPC channel."""

    async def test_register_success(
        self,
        grpc_server_and_stub: tuple[grpc_aio.Server, ControlPlaneStub],
    ) -> None:
        """Happy path: valid token should accept."""
        _, stub = grpc_server_and_stub
        responses = stub.Register(RegisterRequest(
            registration_token="test-token-42",
            node_info=NodeInfo(hostname="stub-node"),
        ))
        collected = [r async for r in responses]
        assert len(collected) == 1
        assert collected[0].accepted is True
        assert collected[0].node_id != ""

    async def test_register_failure(
        self,
        grpc_server_and_stub: tuple[grpc_aio.Server, ControlPlaneStub],
    ) -> None:
        """Sad path: invalid token should reject with UNAUTHENTICATED."""
        _, stub = grpc_server_and_stub
        responses = stub.Register(RegisterRequest(registration_token="bad-token"))
        with pytest.raises(grpc.aio.AioRpcError) as exc_info:
            async for _ in responses:
                pass  # pragma: no cover
        assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED


class TestHeartbeatViaStub:
    """Heartbeat integration tests via gRPC channel."""

    async def test_heartbeat_accepted(
        self,
        grpc_server_and_stub: tuple[grpc_aio.Server, ControlPlaneStub],
    ) -> None:
        """Heartbeat for a non-existent node should be accepted."""
        _, stub = grpc_server_and_stub
        request = HeartbeatRequest(node_id="test-node-id")
        response = await stub.Heartbeat(request)
        assert response.received is True
