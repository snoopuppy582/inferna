from __future__ import annotations

import asyncio
import socket
import sys
import time
from pathlib import Path
from typing import AsyncGenerator, Tuple

import pytest
import pytest_asyncio

# ---------------------------------------------------------------------------
# Ensure the project root is on sys.path so ``proto.cluster_pb2`` etc. are
# importable when running tests from the ``worker/`` directory.
# ---------------------------------------------------------------------------
_project_root = Path(__file__).resolve().parents[1]  # tests/ -> worker/
_inferna_root = _project_root.parent  # Inferna/
if str(_inferna_root) not in sys.path:
    sys.path.insert(0, str(_inferna_root))

import grpc
from grpc import aio as grpc_aio

from inferna_worker.proto.cluster_pb2 import MetricSnapshot, RegisterResponse
from inferna_worker.proto.cluster_pb2_grpc import (
    ControlPlaneServicer,
    add_ControlPlaneServicer_to_server,
)
from inferna_worker.config import WorkerSettings
from inferna_worker.grpc_client import ClusterGrpcClient


# ═══════════════════════════════════════════════════════════════════════════
# Mock control plane
# ═══════════════════════════════════════════════════════════════════════════

class MockControlPlane(ControlPlaneServicer):
    """Minimal mock gRPC server for test scenarios.

    * ``good-token``       -> accepted immediately.
    * ``bad-token``        -> permanently rejected.
    * ``fail-<N>``         -> rejected the first *N* times, then accepted.
    """

    def __init__(self) -> None:
        self.register_calls: int = 0
        self.heartbeat_calls: int = 0

    async def Register(self, request, context):  # type: ignore[misc]
        self.register_calls += 1
        token = request.registration_token

        # fail-N-times helper
        if token.startswith("fail-"):
            parts = token.split("-")
            required_failures = int(parts[1]) if len(parts) >= 2 else 0
            if self.register_calls <= required_failures:
                yield RegisterResponse(
                    accepted=False,
                    node_id="",
                    message=f"Fail attempt {self.register_calls}/{required_failures}",
                )
                return

        if token == "bad-token":
            yield RegisterResponse(
                accepted=False, node_id="", message="Invalid token"
            )
            return

        # Everything else -> accept
        yield RegisterResponse(
            accepted=True, node_id="test-node-id", message="Welcome"
        )

    async def Heartbeat(self, request, context):  # type: ignore[misc]
        self.heartbeat_calls += 1
        from inferna_worker.proto.cluster_pb2 import HeartbeatResponse as _HbRsp

        return _HbRsp(received=True)


# ═══════════════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════════════

@pytest_asyncio.fixture
async def mock_server() -> AsyncGenerator[Tuple[grpc_aio.Server, int, MockControlPlane], None]:
    """Start a ``MockControlPlane`` on a random port.  Yield ``(server, port, servicer)``."""
    server = grpc_aio.server()
    servicer = MockControlPlane()
    add_ControlPlaneServicer_to_server(servicer, server)
    port = server.add_insecure_port("localhost:0")
    await server.start()
    try:
        yield server, port, servicer
    finally:
        await server.stop(None)


@pytest_asyncio.fixture
async def client(mock_server: Tuple[grpc_aio.Server, int, MockControlPlane]) -> AsyncGenerator[ClusterGrpcClient, None]:
    """Return a ``ClusterGrpcClient`` pointed at the mock server (good token)."""
    _server, port, _servicer = mock_server
    config = WorkerSettings(
        server_host="localhost",
        server_grpc_port=port,
        registration_token="good-token",
    )
    client_inst = ClusterGrpcClient(config)
    try:
        yield client_inst
    finally:
        await client_inst.disconnect()


# ═══════════════════════════════════════════════════════════════════════════
# Tests - _build_node_info
# ═══════════════════════════════════════════════════════════════════════════

class TestBuildNodeInfo:
    """Verify the local system info builder."""

    async def test_returns_correct_structure(self) -> None:
        config = WorkerSettings()
        client = ClusterGrpcClient(config)
        info = await client._build_node_info()

        assert info.hostname == socket.gethostname()
        assert info.cpu_cores > 0
        assert info.ram_gb > 0
        # protobuf repeated field — not a plain list but must be iterable
        assert len(info.gpu_info) >= 0  # no GPUMonitor → empty

    async def test_ip_is_empty_string(self) -> None:
        """Server side determines the IP - we send the empty string."""
        config = WorkerSettings()
        client = ClusterGrpcClient(config)
        info = await client._build_node_info()
        assert info.ip == ""


# ═══════════════════════════════════════════════════════════════════════════
# Tests - connect
# ═══════════════════════════════════════════════════════════════════════════

class TestConnect:
    """Test the registration handshake."""

    async def test_valid_token_succeeds(self, mock_server: Tuple[grpc_aio.Server, int, MockControlPlane]) -> None:
        _server, port, _servicer = mock_server
        config = WorkerSettings(
            server_host="localhost",
            server_grpc_port=port,
            registration_token="good-token",
        )
        client = ClusterGrpcClient(config)
        try:
            node_id = await client.connect()
            assert node_id == "test-node-id"
            assert client.node_id == "test-node-id"
            assert client.is_connected
        finally:
            await client.disconnect()

    async def test_invalid_token_keeps_retrying(self, mock_server: Tuple[grpc_aio.Server, int, MockControlPlane]) -> None:
        _server, port, _servicer = mock_server
        config = WorkerSettings(
            server_host="localhost",
            server_grpc_port=port,
            registration_token="bad-token",
        )
        client = ClusterGrpcClient(config)
        try:
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(client.connect(), timeout=4)
            assert not client.is_connected
            assert client.node_id is None
        finally:
            await client.disconnect()


# ═══════════════════════════════════════════════════════════════════════════
# Tests - heartbeat
# ═══════════════════════════════════════════════════════════════════════════

class TestHeartbeat:
    """Test sending metric snapshots."""

    async def test_after_connect_succeeds(self, mock_server: Tuple[grpc_aio.Server, int, MockControlPlane]) -> None:
        _server, port, _servicer = mock_server
        config = WorkerSettings(
            server_host="localhost",
            server_grpc_port=port,
            registration_token="good-token",
        )
        client = ClusterGrpcClient(config)
        try:
            await client.connect()
            metrics = MetricSnapshot(
                gpu_util_percent=50.0,
                vram_used_gb=4.0,
                vram_total_gb=8.0,
                cpu_percent=30.0,
                ram_used_gb=2.0,
                timestamp=1234567890,
            )
            response = await client.heartbeat(metrics)
            assert response.received
        finally:
            await client.disconnect()

    async def test_before_connect_raises(self) -> None:
        config = WorkerSettings()
        client = ClusterGrpcClient(config)
        try:
            metrics = MetricSnapshot()
            with pytest.raises(ConnectionError, match="Not connected"):
                await client.heartbeat(metrics)
        finally:
            await client.disconnect()


# ═══════════════════════════════════════════════════════════════════════════
# Tests - lifecycle helpers
# ═══════════════════════════════════════════════════════════════════════════

class TestWaitForConnection:
    """Block until registration completes."""

    async def test_returns_node_id_when_connected(self, mock_server: Tuple[grpc_aio.Server, int, MockControlPlane]) -> None:
        _server, port, _servicer = mock_server
        config = WorkerSettings(
            server_host="localhost",
            server_grpc_port=port,
            registration_token="good-token",
        )
        client = ClusterGrpcClient(config)
        try:
            await client.connect()
            node_id = await client.wait_for_connection()
            assert node_id == "test-node-id"
        finally:
            await client.disconnect()


class TestDisconnect:
    """Graceful teardown."""

    async def test_clears_connected_state(self, mock_server: Tuple[grpc_aio.Server, int, MockControlPlane]) -> None:
        _server, port, _servicer = mock_server
        config = WorkerSettings(
            server_host="localhost",
            server_grpc_port=port,
            registration_token="good-token",
        )
        client = ClusterGrpcClient(config)
        await client.connect()
        assert client.is_connected

        await client.disconnect()
        assert not client.is_connected
        assert client.node_id == "test-node-id"  # preserves node_id

    async def test_disconnect_is_idempotent(self) -> None:
        config = WorkerSettings()
        client = ClusterGrpcClient(config)
        await client.disconnect()
        await client.disconnect()


# ═══════════════════════════════════════════════════════════════════════════
# Tests - exponential backoff
# ═══════════════════════════════════════════════════════════════════════════

class TestBackoff:
    """Verify retry behaviour on transient failures."""

    async def test_retries_and_eventually_connects(self) -> None:
        """Server rejects the first 2 attempts, then accepts on the 3rd."""
        server = grpc_aio.server()
        servicer = MockControlPlane()
        add_ControlPlaneServicer_to_server(servicer, server)
        port = server.add_insecure_port("localhost:0")
        await server.start()

        try:
            config = WorkerSettings(
                server_host="localhost",
                server_grpc_port=port,
                registration_token="fail-2",
            )
            client = ClusterGrpcClient(config)
            try:
                node_id = await asyncio.wait_for(client.connect(), timeout=12)
                assert node_id == "test-node-id"
                assert servicer.register_calls >= 2
            finally:
                await client.disconnect()
        finally:
            await server.stop(None)

    async def test_backoff_delays_increase(self) -> None:
        """Verify retries don't happen instantly (poor man's check)."""
        server = grpc_aio.server()
        servicer = MockControlPlane()
        add_ControlPlaneServicer_to_server(servicer, server)
        port = server.add_insecure_port("localhost:0")
        await server.start()

        try:
            config = WorkerSettings(
                server_host="localhost",
                server_grpc_port=port,
                registration_token="bad-token",  # always fails
            )
            client = ClusterGrpcClient(config)
            try:
                start = time.monotonic()
                with pytest.raises(asyncio.TimeoutError):
                    await asyncio.wait_for(client.connect(), timeout=4)
                elapsed = time.monotonic() - start
                assert elapsed >= 1.0, (
                    f"Expected at least 1s of backoff, got {elapsed:.2f}s"
                )
            finally:
                await client.disconnect()
        finally:
            await server.stop(None)
