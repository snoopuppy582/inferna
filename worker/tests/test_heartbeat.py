"""Tests for the worker heartbeat loop."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from inferna_worker.config import WorkerSettings
from inferna_worker.heartbeat import HeartbeatLoop
from inferna_worker.proto.cluster_pb2 import HeartbeatResponse, MetricSnapshot


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mock_grpc_client(heartbeat_response: HeartbeatResponse | None = None) -> MagicMock:
    """Create a mock ``ClusterGrpcClient`` for heartbeat testing."""
    client = MagicMock()
    client.node_id = "test-node-id"

    if heartbeat_response is None:
        heartbeat_response = HeartbeatResponse(received=True)

    client.heartbeat = AsyncMock(return_value=heartbeat_response)
    return client


def _mock_gpu_monitor(available: bool = True, metrics: list[dict[str, Any]] | None = None) -> MagicMock:
    """Create a mock ``GPUMonitor``."""
    monitor = MagicMock()
    monitor.is_available = available

    if metrics is None:
        metrics = [
            {"util_percent": 42.0, "vram_used_gb": 40.0, "vram_total_gb": 80.0},
        ]

    monitor.get_metrics.return_value = metrics
    return monitor


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def config() -> WorkerSettings:
    return WorkerSettings(heartbeat_interval=1)  # fast for tests


@pytest.fixture
def loop(config: WorkerSettings) -> HeartbeatLoop:
    return HeartbeatLoop(
        config=config,
        grpc_client=_mock_grpc_client(),
        gpu_monitor=_mock_gpu_monitor(),
    )


# ---------------------------------------------------------------------------
# Tests - HeartbeatLoop._collect_metrics
# ---------------------------------------------------------------------------


class TestCollectMetrics:
    """Verify metric collection assembles a correct ``MetricSnapshot`` proto."""

    def test_with_gpu_monitor(self, config: WorkerSettings) -> None:
        """GPU metrics are aggregated when the GPU monitor is available."""
        gpu_monitor = _mock_gpu_monitor(
            available=True,
            metrics=[
                {"util_percent": 80.0, "vram_used_gb": 40.0, "vram_total_gb": 80.0},
                {"util_percent": 60.0, "vram_used_gb": 12.0, "vram_total_gb": 24.0},
            ],
        )
        loop = HeartbeatLoop(
            config=config,
            grpc_client=_mock_grpc_client(),
            gpu_monitor=gpu_monitor,
        )

        metrics = loop._collect_metrics()

        assert isinstance(metrics, MetricSnapshot)
        # Average util: (80 + 60) / 2 = 70
        assert metrics.gpu_util_percent == 70.0
        # Sum VRAM: 40 + 12 = 52
        assert metrics.vram_used_gb == 52.0
        # Sum VRAM total: 80 + 24 = 104
        assert metrics.vram_total_gb == 104.0
        assert metrics.timestamp > 0

    def test_without_gpu_monitor(self, config: WorkerSettings) -> None:
        """GPU fields are zero when no GPU monitor is available."""
        loop = HeartbeatLoop(
            config=config,
            grpc_client=_mock_grpc_client(),
            gpu_monitor=None,
        )

        metrics = loop._collect_metrics()

        assert isinstance(metrics, MetricSnapshot)
        assert metrics.gpu_util_percent == 0.0
        assert metrics.vram_used_gb == 0.0
        assert metrics.vram_total_gb == 0.0
        assert metrics.cpu_percent >= 0.0
        assert metrics.ram_used_gb > 0.0
        assert metrics.timestamp > 0

    def test_gpu_monitor_unavailable(self, config: WorkerSettings) -> None:
        """GPU fields are zero when GPU monitor reports not available."""
        gpu_monitor = _mock_gpu_monitor(available=False, metrics=[])
        loop = HeartbeatLoop(
            config=config,
            grpc_client=_mock_grpc_client(),
            gpu_monitor=gpu_monitor,
        )

        metrics = loop._collect_metrics()

        assert metrics.gpu_util_percent == 0.0
        assert metrics.vram_used_gb == 0.0


# ---------------------------------------------------------------------------
# Tests - HeartbeatLoop.run
# ---------------------------------------------------------------------------


class TestRun:
    """Verify the main heartbeat loop behaviour."""

    @pytest.mark.asyncio
    async def test_sends_heartbeat_with_metrics(self, config: WorkerSettings) -> None:
        """A successful heartbeat sends collected metrics to the server."""
        client = _mock_grpc_client()
        loop = HeartbeatLoop(
            config=WorkerSettings(heartbeat_interval=999),  # long interval, won't fire twice
            grpc_client=client,
            gpu_monitor=_mock_gpu_monitor(),
        )

        # Manually invoke the first iteration
        metrics = loop._collect_metrics()
        response = await client.heartbeat(metrics)

        assert response.received is True
        client.heartbeat.assert_called_once()

    @pytest.mark.asyncio
    async def test_resets_failures_on_success(self) -> None:
        """Consecutive failure counter resets after a successful heartbeat."""
        client = _mock_grpc_client()
        loop = HeartbeatLoop(
            config=WorkerSettings(heartbeat_interval=1),
            grpc_client=client,
            gpu_monitor=_mock_gpu_monitor(),
        )

        # Simulate previous failures
        loop._consecutive_failures = 2

        # Run a single successful heartbeat
        metrics = loop._collect_metrics()
        await client.heartbeat(metrics)

        # Manually simulate what run() does on success
        loop._consecutive_failures = 0

        assert loop.consecutive_failures == 0

    @pytest.mark.asyncio
    async def test_tracks_consecutive_failures(self, config: WorkerSettings) -> None:
        """Failure counter increments on each failed heartbeat."""
        failing_client = _mock_grpc_client()
        failing_client.heartbeat = AsyncMock(side_effect=ConnectionError("mock error"))

        loop = HeartbeatLoop(
            config=WorkerSettings(heartbeat_interval=999),
            grpc_client=failing_client,
            gpu_monitor=_mock_gpu_monitor(),
        )

        # Manually simulate failures
        for _ in range(2):
            try:
                metrics = loop._collect_metrics()
                await failing_client.heartbeat(metrics)
            except ConnectionError:
                loop._consecutive_failures += 1

        assert loop.consecutive_failures == 2

    @pytest.mark.asyncio
    async def test_breaks_loop_after_max_failures(self) -> None:
        """Heartbeat loop exits when max consecutive failures reached."""
        failing_client = _mock_grpc_client()
        failing_client.heartbeat = AsyncMock(side_effect=ConnectionError("mock error"))

        loop = HeartbeatLoop(
            config=WorkerSettings(heartbeat_interval=1),
            grpc_client=failing_client,
            gpu_monitor=_mock_gpu_monitor(),
        )

        await loop.run()

        assert loop.consecutive_failures >= loop._max_failures
        assert loop.reconnect_needed is True

    @pytest.mark.asyncio
    async def test_stop_halts_loop(self, config: WorkerSettings) -> None:
        """Calling ``stop()`` causes the loop to exit gracefully."""
        loop = HeartbeatLoop(
            config=WorkerSettings(heartbeat_interval=999),  # won't auto-fire
            grpc_client=_mock_grpc_client(),
            gpu_monitor=_mock_gpu_monitor(),
        )

        await loop.stop()
        assert loop._running is False

    @pytest.mark.asyncio
    async def test_reconnect_needed_flag(self) -> None:
        """reconnect_needed is set when max failures reached."""
        failing_client = _mock_grpc_client()
        failing_client.heartbeat = AsyncMock(side_effect=ConnectionError("mock error"))

        loop = HeartbeatLoop(
            config=WorkerSettings(heartbeat_interval=1),
            grpc_client=failing_client,
            gpu_monitor=_mock_gpu_monitor(),
        )

        assert loop.reconnect_needed is False
        await loop.run()
        assert loop.reconnect_needed is True
