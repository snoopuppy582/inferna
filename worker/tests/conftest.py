"""Shared test fixtures for worker tests.

Provides reusable mocks for GPU monitoring, gRPC communication, and
configuration to avoid needing real GPU hardware or a running server.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from inferna_worker.config import WorkerSettings


# =========================================================================
# Configuration fixtures
# =========================================================================


@pytest.fixture
def config() -> WorkerSettings:
    """Return a ``WorkerSettings`` with aggressive timing for fast tests."""
    return WorkerSettings(
        heartbeat_interval=1,
        server_host="localhost",
        server_grpc_port=50051,
        registration_token="test-token",
        log_level="CRITICAL",
    )


# =========================================================================
# Mock GPU monitor
# =========================================================================


def build_mock_gpu_monitor(
    available: bool = True,
    metrics: list[dict[str, Any]] | None = None,
) -> MagicMock:
    """Build a mock ``GPUMonitor`` with canned data.

    Parameters
    ----------
    available:
        Whether ``is_available`` should return ``True``.
    metrics:
        List of metric dicts to return from ``get_metrics()``.
        Defaults to a single 80% utilised A100.
    """
    monitor = MagicMock()
    monitor.is_available = available

    if metrics is None:
        metrics = [
            {
                "util_percent": 80.0,
                "vram_used_gb": 40.0,
                "vram_total_gb": 80.0,
            },
        ]

    monitor.get_metrics.return_value = metrics
    return monitor


@pytest.fixture
def gpu_monitor() -> MagicMock:
    """Fixture providing a default mock GPU monitor."""
    return build_mock_gpu_monitor()


# =========================================================================
# Mock gRPC client
# =========================================================================


def build_mock_grpc_client(
    node_id: str = "test-node-id",
    register_accepted: bool = True,
) -> MagicMock:
    """Build a mock ``ClusterGrpcClient``.

    Parameters
    ----------
    node_id:
        The node ID the client believes it was assigned.
    register_accepted:
        Whether registration is accepted on first attempt.
    """
    client = MagicMock()
    client.node_id = node_id

    from inferna_worker.proto.cluster_pb2 import HeartbeatResponse

    client.register = AsyncMock()
    client.register.return_value.accepted = register_accepted
    client.register.return_value.node_id = node_id

    client.heartbeat = AsyncMock(return_value=HeartbeatResponse(received=True))
    client.send_metrics = AsyncMock()
    return client


@pytest.fixture
def grpc_client() -> MagicMock:
    """Fixture providing a default mock gRPC client."""
    return build_mock_grpc_client()
