"""Heartbeat loop that periodically sends metrics to the server."""

from __future__ import annotations

import asyncio

import structlog

from inferna_worker.config import WorkerSettings
from inferna_worker.grpc_client import ClusterGrpcClient
from inferna_worker.proto.cluster_pb2 import MetricSnapshot

# GPUMonitor may not be available — handle gracefully at runtime while
# keeping the type checker happy.
GPUMonitor: type = None  # type: ignore[assignment]
try:
    from inferna_worker.gpu_monitor import GPUMonitor as _GPUMonitor  # type: ignore[import-untyped]

    GPUMonitor = _GPUMonitor  # type: ignore[assignment]
except ImportError:
    pass

logger = structlog.get_logger()


class HeartbeatLoop:
    """Periodically collects system metrics and sends them to the server.

    Tracks consecutive failures and signals a reconnect to the lifecycle
    when the maximum number of failures is reached.
    """

    def __init__(
        self,
        config: WorkerSettings,
        grpc_client: ClusterGrpcClient,
        gpu_monitor: GPUMonitor | None,  # type: ignore[valid-type]
    ) -> None:
        self._config = config
        self._client = grpc_client
        self._gpu_monitor = gpu_monitor
        self._log = logger.bind(heartbeat_interval=config.heartbeat_interval)
        self._consecutive_failures = 0
        self._max_failures = 3
        self._running = False
        self._reconnect_needed = False

    # ── Public API ───────────────────────────────────────────────────────

    @property
    def consecutive_failures(self) -> int:
        """Number of consecutive heartbeat failures."""
        return self._consecutive_failures

    @property
    def reconnect_needed(self) -> bool:
        """``True`` when the loop has signalled that a reconnect is needed."""
        return self._reconnect_needed

    async def run(self) -> None:
        """Main heartbeat loop: send metrics every N seconds.

        The loop runs until :meth:`stop` is called or the worker lifecycle
        enters a terminal state.  When the configured maximum number of
        consecutive failures is exceeded, ``reconnect_needed`` is set and
        the loop returns early.
        """
        self._running = True
        self._log.info("heartbeat_loop_started")

        while self._running:
            try:
                metrics = self._collect_metrics()
                response = await self._client.heartbeat(metrics)
                self._consecutive_failures = 0

                # Handle any pending commands from the server
                if response.pending_commands:
                    self._log.info(
                        "pending_commands_received",
                        count=len(response.pending_commands),
                    )
                    for cmd in response.pending_commands:
                        self._log.info(
                            "received_command",
                            command_type=cmd.type,
                            command_id=cmd.command_id,
                        )
                        # Stub: just log the command for now.
                        # Task 11 (vLLM) will handle DEPLOY_MODEL.

            except Exception as exc:
                self._consecutive_failures += 1
                self._log.warning(
                    "heartbeat_failed",
                    error=str(exc),
                    consecutive_failures=self._consecutive_failures,
                )

                if self._consecutive_failures >= self._max_failures:
                    self._log.error(
                        "heartbeat_max_failures_reached",
                        max_failures=self._max_failures,
                    )
                    self._reconnect_needed = True
                    break

            await asyncio.sleep(self._config.heartbeat_interval)

        self._log.info("heartbeat_loop_stopped")

    async def stop(self) -> None:
        """Signal the loop to exit on the next iteration."""
        self._running = False
        self._log.info("heartbeat_loop_stopping")

    # ── Internal helpers ─────────────────────────────────────────────────

    def _collect_metrics(self) -> MetricSnapshot:
        """Collect current GPU / CPU metrics into a ``MetricSnapshot`` proto.

        When no GPU monitor is available, GPU fields are left at zero.
        """
        import time

        import psutil

        gpu_util = 0.0
        vram_used = 0.0
        vram_total = 0.0

        if self._gpu_monitor is not None and self._gpu_monitor.is_available:
            metrics_list = self._gpu_monitor.get_metrics()
            if metrics_list:
                # Aggregate across all detected GPUs
                gpu_util = sum(m["util_percent"] for m in metrics_list) / len(metrics_list)
                vram_used = sum(m["vram_used_gb"] for m in metrics_list)
                vram_total = sum(m["vram_total_gb"] for m in metrics_list)

        cpu_percent = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()

        return MetricSnapshot(
            gpu_util_percent=gpu_util,
            vram_used_gb=vram_used,
            vram_total_gb=vram_total,
            cpu_percent=cpu_percent,
            ram_used_gb=round(ram.used / (1024**3), 1),
            timestamp=int(time.time() * 1000),
        )
