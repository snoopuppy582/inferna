"""End-to-end integration tests for the Inferna platform.

Simulates server-worker communication with fully mocked backends.
No Docker, real GPU, or HuggingFace downloads required.
"""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, AsyncGenerator
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from grpc import aio as grpc_aio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.api.router import api_router
from inferna_server.config import Settings
from inferna_server.database import get_db
from inferna_server.grpc_server.server import ControlPlaneServiceImpl
from inferna_server.models.base import AsyncBase
from inferna_server.models.node import Node
from inferna_server.proto.cluster_pb2 import (
    HeartbeatRequest,
    MetricSnapshot as ProtoMetricSnapshot,
    NodeInfo,
    RegisterRequest,
)
from inferna_server.proto.cluster_pb2_grpc import (
    ControlPlaneStub,
    add_ControlPlaneServicer_to_server,
)
from inferna_server.services.event_bus import EventBus


# =========================================================================
# Shared fixtures — single database for both gRPC and HTTP
# =========================================================================


@pytest_asyncio.fixture
async def shared_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Single in-memory SQLite engine shared across all components."""
    eng = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with eng.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def shared_factory(
    shared_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Session factory backed by the shared engine."""
    return async_sessionmaker(
        shared_engine, class_=AsyncSession, expire_on_commit=False
    )


@pytest_asyncio.fixture
async def grpc_env(
    shared_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[dict[str, Any], None]:
    """gRPC server + stub sharing the integration test database."""
    config = Settings(registration_token="integration-test-token")
    event_bus = EventBus()

    server = grpc_aio.server()
    impl = ControlPlaneServiceImpl(
        config=config,
        db_factory=shared_factory,
        command_queues=defaultdict(deque),
        log_buffers=defaultdict(deque),
        event_bus=event_bus,
    )
    add_ControlPlaneServicer_to_server(impl, server)
    port = server.add_insecure_port("0.0.0.0:0")
    assert port > 0
    await server.start()

    channel = grpc_aio.insecure_channel(f"localhost:{port}")
    stub = ControlPlaneStub(channel)

    yield {
        "stub": stub,
        "config": config,
    }

    await channel.close()
    await server.stop(grace=1)


@pytest_asyncio.fixture
async def fastapi_app(
    shared_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[Any, None]:
    """FastAPI app wired to the same database as the gRPC server."""
    from fastapi import FastAPI

    app = FastAPI()
    app.state.grpc_server = MagicMock()
    app.include_router(api_router)

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with shared_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    yield app
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def async_client(fastapi_app) -> AsyncGenerator[AsyncClient, None]:
    """HTTP client for integration tests."""
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# =========================================================================
# Integration test classes
# =========================================================================


class TestRegisterAndHeartbeatFlow:
    """Register a worker → verify via API → send heartbeat → verify metrics."""

    async def test_register_node_appears_in_api(
        self,
        async_client: AsyncClient,
        grpc_env: dict[str, Any],
    ) -> None:
        """After registering via gRPC, the node appears in the API list."""
        stub: ControlPlaneStub = grpc_env["stub"]

        # ── Register via gRPC ───────────────────────────────────────
        responses = stub.Register(
            RegisterRequest(
                registration_token="integration-test-token",
                node_info=NodeInfo(hostname="e2e-node"),
            )
        )
        reg_response = [r async for r in responses][0]
        assert reg_response.accepted is True
        node_id = reg_response.node_id

        # ── Verify via HTTP API ─────────────────────────────────────
        resp = await async_client.get("/api/v1/nodes")
        assert resp.status_code == 200
        body = resp.json()
        node_ids = [n["id"] for n in body]
        assert node_id in node_ids, f"Node {node_id} not found in {node_ids}"

    async def test_heartbeat_updates_metrics(
        self,
        async_client: AsyncClient,
        grpc_env: dict[str, Any],
    ) -> None:
        """After registration and heartbeat, node has metrics via API."""
        stub: ControlPlaneStub = grpc_env["stub"]

        # Register
        responses = stub.Register(
            RegisterRequest(
                registration_token="integration-test-token",
                node_info=NodeInfo(hostname="metrics-node"),
            )
        )
        reg = [r async for r in responses][0]
        node_id = reg.node_id

        # Send heartbeat with metrics
        hb_request = HeartbeatRequest(
            node_id=node_id,
            metrics=ProtoMetricSnapshot(
                gpu_util_percent=75.0,
                vram_used_gb=32.0,
                vram_total_gb=80.0,
                cpu_percent=45.0,
                ram_used_gb=16.0,
            ),
        )
        hb_response = await stub.Heartbeat(hb_request)
        assert hb_response.received is True

        # Check metrics via API
        resp = await async_client.get(f"/api/v1/nodes/{node_id}/metrics")
        assert resp.status_code == 200
        metrics = resp.json()
        assert len(metrics) == 1
        assert metrics[0]["gpu_util_percent"] == 75.0


class TestDeployAndListFlow:
    """Create a deployment through the API and verify it's listed."""

    async def test_create_and_list_deployment(
        self,
        async_client: AsyncClient,
        grpc_env: dict[str, Any],
        shared_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """Requires seed data: model, node, GPU — then create a deployment."""
        from inferna_server.models.gpu import GPU
        from inferna_server.models.model import ModelMetadata

        async with shared_factory() as session:
            model = ModelMetadata(
                name="test-model",
                hf_repo_id="test-org/test-model",
                format="gguf",
                param_count=1_000_000_000,
                required_vram_gb=8.0,
            )
            session.add(model)
            await session.flush()
            model_id = str(model.id)

            node = Node(
                hostname="integration-node",
                status="online",
                last_seen_at=datetime.now(timezone.utc),
            )
            session.add(node)
            await session.flush()
            node_id = str(node.id)

            gpu = GPU(
                node_id=node_id,
                model="NVIDIA T4",
                vram_total_gb=16.0,
                vram_used_gb=2.0,
                index=0,
            )
            session.add(gpu)
            await session.commit()

        # ── Create deployment via API ───────────────────────────────
        resp = await async_client.post(
            "/api/v1/deployments",
            json={
                "model_id": model_id,
                "node_id": node_id,
            },
        )

        # Verify 202 response with pending status
        assert resp.status_code == 202, (
            f"Expected 202, got {resp.status_code}: {resp.text}"
        )
        body = resp.json()
        assert body["status"] == "pending"
        deployment_id = body["id"]

        # ── List deployments ────────────────────────────────────────
        resp = await async_client.get("/api/v1/deployments")
        assert resp.status_code == 200
        deployments = resp.json()
        dep_ids = [d["id"] for d in deployments]
        assert deployment_id in dep_ids
