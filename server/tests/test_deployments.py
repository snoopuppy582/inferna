"""Tests for the Model Deployment API and deployment service."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from inferna_server.api.deployments import router as deployments_router
from inferna_server.models.base import AsyncBase
from inferna_server.models.gpu import GPU
from inferna_server.models.model import ModelMetadata
from inferna_server.models.node import Node
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# =========================================================================
# Fixtures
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
async def seed_data(db_session: AsyncSession) -> dict[str, str]:
    """Insert seed model metadata, node, and GPU records.

    Returns a dict with ``model_id``, ``node_id`` keys for the
    primary test data.
    """
    # ── Model ────────────────────────────────────────────────────────
    model = ModelMetadata(
        name="llama-7b",
        hf_repo_id="meta-llama/Llama-2-7b",
        format="gguf",
        param_count=7_000_000_000,
        required_vram_gb=14.0,
    )
    db_session.add(model)
    await db_session.flush()
    model_id = str(model.id)

    # ── Node ─────────────────────────────────────────────────────────
    node = Node(
        hostname="gpu-node-01",
        ip="192.168.1.10",
        status="online",
    )
    db_session.add(node)
    await db_session.flush()
    node_id = str(node.id)

    # ── GPU(s) on the node (2x 24 GB cards = 48 GB total) ───────────
    for i in range(2):
        gpu = GPU(
            node_id=node_id,
            model="NVIDIA A10",
            vram_total_gb=24.0,
            vram_used_gb=0.0,
            util_percent=0.0,
            index=i,
            uuid=f"GPU-{i}-{node_id[:8]}",
        )
        db_session.add(gpu)

    await db_session.commit()

    return {"model_id": model_id, "node_id": node_id}


@pytest_asyncio.fixture
async def seed_data_with_heartbeat(db_session: AsyncSession) -> dict[str, str]:
    """Like seed_data but sets last_seen_at so auto-scheduler accepts node."""
    model = ModelMetadata(
        name="llama-7b",
        hf_repo_id="meta-llama/Llama-2-7b",
        format="gguf",
        param_count=7_000_000_000,
        required_vram_gb=14.0,
    )
    db_session.add(model)
    await db_session.flush()
    model_id = str(model.id)

    node = Node(
        hostname="gpu-node-01",
        ip="192.168.1.10",
        status="online",
        last_seen_at=datetime.now(timezone.utc),
    )
    db_session.add(node)
    await db_session.flush()
    node_id = str(node.id)

    for i in range(2):
        db_session.add(
            GPU(
                node_id=node_id,
                model="NVIDIA A10",
                vram_total_gb=24.0,
                vram_used_gb=0.0,
                util_percent=0.0,
                index=i,
                uuid=f"GPU-{i}-{node_id[:8]}",
            )
        )

    await db_session.commit()

    return {"model_id": model_id, "node_id": node_id}


@pytest_asyncio.fixture
async def offline_node(db_session: AsyncSession) -> str:
    """Insert an offline node (without GPUs) for error-path tests."""
    node = Node(
        hostname="offline-node",
        ip="192.168.1.99",
        status="offline",
    )
    db_session.add(node)
    await db_session.commit()
    await db_session.refresh(node)
    return str(node.id)


@pytest_asyncio.fixture
async def vram_starved_node(db_session: AsyncSession) -> str:
    """A node whose GPUs are almost full (2 GB free)."""
    node = Node(
        hostname="vram-starved",
        status="online",
    )
    db_session.add(node)
    await db_session.flush()
    node_id = str(node.id)

    # Single 8 GB GPU with 6 GB already used → 2 GB free
    gpu = GPU(
        node_id=node_id,
        model="NVIDIA T4",
        vram_total_gb=8.0,
        vram_used_gb=6.0,
        util_percent=75.0,
        index=0,
        uuid=f"GPU-VRAM-{node_id[:8]}",
    )
    db_session.add(gpu)
    await db_session.commit()

    return node_id


# =========================================================================
# Mock gRPC server helper
# =========================================================================


class MockGrpcServer:
    """A mock that records ``queue_command`` calls for verification."""

    def __init__(self) -> None:
        self.commands: list[tuple[str, str, str]] = []

    def queue_command(self, node_id: str, command_type: str, payload: str = "") -> None:
        self.commands.append((node_id, command_type, payload))


# =========================================================================
# App factory
# =========================================================================


@pytest_asyncio.fixture
async def app(
    engine: AsyncEngine,
    seed_data: dict[str, str],
) -> FastAPI:
    """Build a FastAPI app that uses the test DB and a mock gRPC server."""
    from inferna_server.database import get_db as _orig_get_db

    # ── Patch database globals ────────────────────────────────────────
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    mock_grpc = MockGrpcServer()

    test_app = FastAPI()
    test_app.state.grpc_server = mock_grpc
    test_app.include_router(deployments_router, prefix="/api/v1")

    # Override the DB dependency
    test_app.dependency_overrides[_orig_get_db] = override_get_db

    return test_app


# =========================================================================
# Tests
# =========================================================================


class TestCreateDeployment:
    """Tests for ``POST /api/v1/deployments``."""

    async def test_successful_creation(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
    ) -> None:
        """A valid request returns 202 and queues a gRPC command."""
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": seed_data["node_id"],
                },
            )

        assert resp.status_code == 202
        body = resp.json()
        assert "id" in body
        assert body["status"] == "pending"

        # Verify the mock gRPC server received a DEPLOY_MODEL command
        grpc_server: MockGrpcServer = app.state.grpc_server
        assert len(grpc_server.commands) == 1
        node_id, cmd_type, payload = grpc_server.commands[0]
        assert cmd_type == "DEPLOY_MODEL"
        assert node_id == seed_data["node_id"]

        payload_data = json.loads(payload)
        assert payload_data["deployment_id"] == body["id"]
        assert payload_data["model_id"] == seed_data["model_id"]

    async def test_with_custom_engine_config(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
    ) -> None:
        """A custom engine config is forwarded correctly."""
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": seed_data["node_id"],
                    "engine_config": {"quantization": "q4_0", "tensor_parallel_size": 2},
                },
            )

        assert resp.status_code == 202
        grpc_server: MockGrpcServer = app.state.grpc_server
        assert len(grpc_server.commands) == 1
        payload_data = json.loads(grpc_server.commands[0][2])
        assert payload_data["engine_config"]["quantization"] == "q4_0"
        assert payload_data["engine_config"]["tensor_parallel_size"] == 2

    async def test_offline_node_returns_400(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
        offline_node: str,
    ) -> None:
        """Deploying to an offline node fails with 400."""
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": offline_node,
                },
            )

        assert resp.status_code == 400
        assert "offline" in resp.json()["detail"].lower()

    async def test_insufficient_vram_returns_400(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
        vram_starved_node: str,
    ) -> None:
        """Deploying to a node with insufficient VRAM fails with 400."""
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": vram_starved_node,
                },
            )

        # Model requires 14 GB, node only has 2 GB free
        assert resp.status_code == 400
        assert "vram" in resp.json()["detail"].lower() or "vram" in resp.text.lower()


class TestListDeployments:
    """Tests for ``GET /api/v1/deployments``."""

    async def test_empty_when_no_deployments(self, app: FastAPI) -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/api/v1/deployments")

        assert resp.status_code == 200
        assert resp.json() == []

    async def test_returns_deployments(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
    ) -> None:
        """After creating a deployment, list should include it."""
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # Create a deployment first
            create_resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": seed_data["node_id"],
                },
            )
            assert create_resp.status_code == 202
            created_id = create_resp.json()["id"]

            # List deployments
            list_resp = await client.get("/api/v1/deployments")

        assert list_resp.status_code == 200
        items = list_resp.json()
        assert len(items) >= 1
        ids = [item["id"] for item in items]
        assert created_id in ids


class TestGetDeployment:
    """Tests for ``GET /api/v1/deployments/{id}``."""

    async def test_get_existing(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
    ) -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # Create
            create_resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": seed_data["node_id"],
                },
            )
            assert create_resp.status_code == 202
            deployment_id = create_resp.json()["id"]

            # Get by ID
            get_resp = await client.get(f"/api/v1/deployments/{deployment_id}")

        assert get_resp.status_code == 200
        item = get_resp.json()
        assert item["id"] == deployment_id
        assert item["model_id"] == seed_data["model_id"]
        assert item["node_id"] == seed_data["node_id"]
        assert item["status"] == "pending"
        assert item["engine_config"] is not None
        assert item["started_at"] is not None

    async def test_get_nonexistent_returns_404(self, app: FastAPI) -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/api/v1/deployments/nonexistent-id")

        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()


class TestDeleteDeployment:
    """Tests for ``DELETE /api/v1/deployments/{id}``."""

    async def test_delete_existing(
        self,
        app: FastAPI,
        seed_data: dict[str, str],
    ) -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # Create
            create_resp = await client.post(
                "/api/v1/deployments",
                json={
                    "model_id": seed_data["model_id"],
                    "node_id": seed_data["node_id"],
                },
            )
            assert create_resp.status_code == 202
            deployment_id = create_resp.json()["id"]

            # Delete
            del_resp = await client.delete(
                f"/api/v1/deployments/{deployment_id}"
            )

        assert del_resp.status_code == 204

        # Verify an UNLOAD_MODEL command was queued
        grpc_server: MockGrpcServer = app.state.grpc_server
        unload_commands = [
            cmd for cmd in grpc_server.commands if cmd[1] == "UNLOAD_MODEL"
        ]
        assert len(unload_commands) >= 1

        # Verify status became "unloading"
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            get_resp = await client.get(f"/api/v1/deployments/{deployment_id}")

        assert get_resp.status_code == 200
        assert get_resp.json()["status"] == "unloading"

    async def test_delete_nonexistent_returns_404(self, app: FastAPI) -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.delete("/api/v1/deployments/nonexistent-id")

        assert resp.status_code == 404


class TestDeploymentService:
    """Direct unit tests for ``DeploymentService``."""

    async def test_update_status(
        self,
        engine: AsyncEngine,
        seed_data: dict[str, str],
    ) -> None:
        """``update_status`` correctly changes the deployment status."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        scheduler = SimpleScheduler()
        service = DeploymentService(scheduler, grpc_server=None)

        # Create a deployment via service
        async with factory() as session:
            deployment = await service.create_deployment(
                session,
                model_id=seed_data["model_id"],
                node_id=seed_data["node_id"],
            )
            dep_id = str(deployment.id)

        # Update status to "downloading"
        async with factory() as session:
            await service.update_status(
                session,
                deployment_id=dep_id,
                status="downloading",
            )

        # Update to "ready"
        async with factory() as session:
            await service.update_status(
                session,
                deployment_id=dep_id,
                status="ready",
            )

        # Verify final state
        async with factory() as session:
            dep = await service.get_deployment(session, dep_id)

        assert dep is not None
        assert dep.status == "ready"
        assert dep.finished_at is not None

    async def test_update_status_with_error(
        self,
        engine: AsyncEngine,
        seed_data: dict[str, str],
    ) -> None:
        """Status update with error message stores the error."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        scheduler = SimpleScheduler()
        service = DeploymentService(scheduler, grpc_server=None)

        async with factory() as session:
            dep = await service.create_deployment(
                session,
                model_id=seed_data["model_id"],
                node_id=seed_data["node_id"],
            )
            dep_id = str(dep.id)

        async with factory() as session:
            await service.update_status(
                session,
                deployment_id=dep_id,
                status="error",
                error="CUDA out of memory",
            )

        async with factory() as session:
            dep = await service.get_deployment(session, dep_id)

        assert dep is not None
        assert dep.status == "error"
        assert dep.error_message == "CUDA out of memory"
        assert dep.finished_at is not None

    async def test_grpc_command_queued_on_create(
        self,
        engine: AsyncEngine,
        seed_data: dict[str, str],
    ) -> None:
        """Verify ``queue_command`` is called during deployment creation."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        scheduler = SimpleScheduler()
        mock_grpc = MockGrpcServer()
        service = DeploymentService(scheduler, grpc_server=mock_grpc)

        async with factory() as session:
            _dep = await service.create_deployment(
                session,
                model_id=seed_data["model_id"],
                node_id=seed_data["node_id"],
            )

        assert len(mock_grpc.commands) == 1
        node_id, cmd_type, _ = mock_grpc.commands[0]
        assert cmd_type == "DEPLOY_MODEL"
        assert node_id == seed_data["node_id"]

    async def test_list_deployments_ordered(
        self,
        engine: AsyncEngine,
        seed_data: dict[str, str],
    ) -> None:
        """Deployments are returned newest-first."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        service = DeploymentService(SimpleScheduler())

        async with factory() as session:
            await service.create_deployment(
                session,
                model_id=seed_data["model_id"],
                node_id=seed_data["node_id"],
            )
            await service.create_deployment(
                session,
                model_id=seed_data["model_id"],
                node_id=seed_data["node_id"],
            )

            deps = await service.get_deployments(session)

        assert len(deps) == 2
        # Newest first
        assert deps[0].started_at >= deps[1].started_at

    async def test_delete_deployment_queues_unload(
        self,
        engine: AsyncEngine,
        seed_data: dict[str, str],
    ) -> None:
        """Deleting a deployment queues UNLOAD_MODEL and sets status."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        mock_grpc = MockGrpcServer()
        service = DeploymentService(SimpleScheduler(), grpc_server=mock_grpc)

        async with factory() as session:
            dep = await service.create_deployment(
                session,
                model_id=seed_data["model_id"],
                node_id=seed_data["node_id"],
            )
            dep_id = str(dep.id)

            # Delete
            deleted = await service.delete_deployment(session, dep_id)

        assert deleted is not None
        assert deleted.status == "unloading"

        assert len(mock_grpc.commands) == 2  # DEPLOY_MODEL + UNLOAD_MODEL
        assert mock_grpc.commands[1][1] == "UNLOAD_MODEL"

    async def test_get_deployments_empty_no_seed(
        self,
        engine: AsyncEngine,
    ) -> None:
        """get_deployments returns empty list when nothing is deployed."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        service = DeploymentService(SimpleScheduler())

        async with factory() as session:
            deps = await service.get_deployments(session)

        assert deps == []

    async def test_update_status_nonexistent(
        self,
        engine: AsyncEngine,
        seed_data: dict[str, str],
    ) -> None:
        """update_status on non-existent deployment does not raise."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        service = DeploymentService(SimpleScheduler())

        async with factory() as session:
            # Should not raise
            dep = await service.update_status(
                session,
                deployment_id="nonexistent-id",
                status="ready",
            )
            assert dep is None

    async def test_get_deployment_nonexistent(
        self,
        engine: AsyncEngine,
    ) -> None:
        """get_deployment returns None for non-existent ID."""
        from inferna_server.scheduler.stub import SimpleScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        service = DeploymentService(SimpleScheduler())

        async with factory() as session:
            dep = await service.get_deployment(session, "nonexistent-id")

        assert dep is None


class TestAutoScheduleIntegration:
    """Tests for auto-scheduling through the deployment API."""

    async def test_auto_schedule_through_api(
        self,
        engine: AsyncEngine,
        seed_data_with_heartbeat: dict[str, str],
    ) -> None:
        """POST without node_id triggers auto-schedule to eligible node."""
        from inferna_server.scheduler.auto import AutoScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        mock_grpc = MockGrpcServer()

        service = DeploymentService(AutoScheduler(), grpc_server=mock_grpc)

        async with factory() as session:
            deployment = await service.create_deployment(
                session,
                model_id=seed_data_with_heartbeat["model_id"],
            )

        assert deployment is not None
        assert deployment.status == "pending"
        assert deployment.node_id is not None
        # gRPC command should have been queued
        assert len(mock_grpc.commands) == 1
        assert mock_grpc.commands[0][1] == "DEPLOY_MODEL"

    async def test_auto_schedule_uses_auto_scheduler(
        self,
        engine: AsyncEngine,
        seed_data_with_heartbeat: dict[str, str],
    ) -> None:
        """Auto-scheduler selects the seeded node when it's eligible."""
        from inferna_server.scheduler.auto import AutoScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        mock_grpc = MockGrpcServer()
        service = DeploymentService(AutoScheduler(), grpc_server=mock_grpc)

        async with factory() as session:
            deployment = await service.create_deployment(
                session,
                model_id=seed_data_with_heartbeat["model_id"],
            )

        assert deployment is not None
        # The seed_data node has 48 GB VRAM total, model needs 14 GB
        # AutoScheduler should select this node
        assert deployment.node_id is not None

    async def test_manual_node_id_respected_with_auto(
        self,
        engine: AsyncEngine,
        seed_data_with_heartbeat: dict[str, str],
    ) -> None:
        """Explicit node_id is respected even with AutoScheduler."""
        from inferna_server.scheduler.auto import AutoScheduler
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        mock_grpc = MockGrpcServer()
        service = DeploymentService(AutoScheduler(), grpc_server=mock_grpc)

        async with factory() as session:
            deployment = await service.create_deployment(
                session,
                model_id=seed_data_with_heartbeat["model_id"],
                node_id=seed_data_with_heartbeat["node_id"],
            )

        assert deployment is not None
        assert deployment.node_id == seed_data_with_heartbeat["node_id"]

    async def test_create_deployment_missing_model(
        self,
        engine: AsyncEngine,
        seed_data_with_heartbeat: dict[str, str],
    ) -> None:
        """Creating a deployment with a non-existent model raises error."""
        from inferna_server.scheduler.auto import AutoScheduler
        from inferna_server.scheduler.stub import InsufficientResourcesError
        from inferna_server.services.deployment_service import DeploymentService

        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        mock_grpc = MockGrpcServer()
        service = DeploymentService(AutoScheduler(), grpc_server=mock_grpc)

        async with factory() as session:
            with pytest.raises(InsufficientResourcesError, match="not found"):
                await service.create_deployment(
                    session,
                    model_id="nonexistent-model-id",
                    node_id=seed_data_with_heartbeat["node_id"],
                )
