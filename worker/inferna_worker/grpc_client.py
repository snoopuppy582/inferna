from __future__ import annotations

import asyncio
import socket
from typing import Any

import structlog
from grpc import aio as grpc_aio

from inferna_worker.config import WorkerSettings
from inferna_worker.proto.cluster_pb2 import (
    GPUInfo,
    HeartbeatRequest,
    HeartbeatResponse,
    MetricSnapshot,
    NodeInfo,
    RegisterRequest,
)
from inferna_worker.proto.cluster_pb2_grpc import ControlPlaneStub

# GPUMonitor may not exist yet — handle gracefully at runtime while
# keeping the type checker happy.
GPUMonitor: Any = None
try:
    from inferna_worker.gpu_monitor import GPUMonitor as _GPUMonitor  # type: ignore[import-untyped]

    GPUMonitor = _GPUMonitor
except ImportError:
    pass

logger = structlog.get_logger()


class ClusterGrpcClient:
    """gRPC client for the Inferna cluster control plane.

    Handles connection lifecycle: channel creation, registration handshake,
    heartbeat, and graceful disconnection with exponential backoff.
    """

    def __init__(
        self,
        config: WorkerSettings,
        gpu_monitor: Any | None = None,
    ) -> None:
        self.config = config
        self.gpu_monitor = gpu_monitor
        self._channel: grpc_aio.Channel | None = None
        self._stub: ControlPlaneStub | None = None
        self._node_id: str | None = None
        self._connected = asyncio.Event()
        self._log = logger.bind(server=f"{config.server_host}:{config.server_grpc_port}")

    # ── Public properties ──────────────────────────────────────────

    @property
    def node_id(self) -> str | None:
        """Return the assigned node ID, or *None* before registration."""
        return self._node_id

    @property
    def is_connected(self) -> bool:
        """*True* after a successful registration handshake."""
        return self._connected.is_set()

    # ── Connection ─────────────────────────────────────────────────

    async def connect(self) -> str:
        """Connect to the control plane and register this worker.

        Creates a gRPC channel, builds ``NodeInfo`` from local system
        details (hostname, CPU / RAM, optional GPU info), and performs
        the ``Register`` RPC.  Retries with exponential backoff on any
        failure.

        Returns the ``node_id`` assigned by the server.
        """
        backoff = 1.0
        max_backoff = 30.0

        while True:
            try:
                # Create fresh channel & stub (close previous if retrying)
                if self._channel is not None:
                    await self._channel.close()

                self._channel = grpc_aio.insecure_channel(
                    f"{self.config.server_host}:{self.config.server_grpc_port}",
                    options=[
                        ("grpc.keepalive_time_ms", 10000),
                        ("grpc.keepalive_timeout_ms", 5000),
                        ("grpc.keepalive_permit_without_calls", True),
                    ],
                )
                self._stub = ControlPlaneStub(self._channel)
                stub: ControlPlaneStub = self._stub

                # Build system information
                node_info = await self._build_node_info()

                # Register (unary_stream — receive first response)
                assert stub is not None  # help type-narrowing
                async for response in stub.Register(
                    RegisterRequest(
                        node_info=node_info,
                        registration_token=self.config.registration_token,
                    )
                ):
                    if response.accepted:
                        self._node_id = response.node_id
                        self._connected.set()
                        self._log.info(
                            "registered",
                            node_id=response.node_id,
                            message=response.message,
                        )
                        return response.node_id

                    self._log.warning(
                        "registration_rejected",
                        message=response.message,
                    )
                    # Fall through to retry below

                # Stream ended without a single response
                raise ConnectionError("Empty registration response stream")

            except Exception as exc:
                self._log.warning(
                    "connection_failed",
                    error=str(exc),
                    retry_in_s=backoff,
                )
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)

    async def _build_node_info(self) -> NodeInfo:
        """Build a ``NodeInfo`` protobuf from local system data."""
        import psutil

        hostname = socket.gethostname()

        # GPU info from optional GPUMonitor
        gpu_infos: list[GPUInfo] = []
        if self.gpu_monitor is not None:
            try:
                gpu_list = self.gpu_monitor.get_gpu_info()
                for gpu in gpu_list:
                    gpu_infos.append(
                        GPUInfo(
                            model=gpu.get("model", "unknown"),
                            vram_total_gb=gpu.get("vram_total_gb", 0.0),
                            vram_used_gb=gpu.get("vram_used_gb", 0.0),
                            util_percent=gpu.get("util_percent", 0.0),
                            uuid=gpu.get("uuid", ""),
                        )
                    )
            except Exception as exc:
                self._log.warning("gpu_info_failed", error=str(exc))

        # CPU / RAM via psutil
        cpu_cores = psutil.cpu_count()
        ram_gb = round(psutil.virtual_memory().total / (1024**3), 1)

        return NodeInfo(
            hostname=hostname,
            ip="",  # determined server-side from connection
            geolocation="",
            gpu_info=gpu_infos,
            cpu_cores=cpu_cores,
            ram_gb=ram_gb,
            cuda_version="",  # populated by GPUMonitor if available
        )

    # ── Heartbeat ──────────────────────────────────────────────────

    async def heartbeat(self, metrics: MetricSnapshot) -> HeartbeatResponse:
        """Send a heartbeat with the given ``metrics`` snapshot.

        Raises ``ConnectionError`` when not yet registered.
        """
        if self._stub is None or self._node_id is None:
            raise ConnectionError("Not connected")

        request = HeartbeatRequest(node_id=self._node_id, metrics=metrics)
        return await self._stub.Heartbeat(request)

    # ── Lifecycle helpers ──────────────────────────────────────────

    async def disconnect(self) -> None:
        """Gracefully close the gRPC channel."""
        self._connected.clear()
        if self._channel is not None:
            await self._channel.close()
            self._channel = None
            self._stub = None
            self._log.info("disconnected")

    async def wait_for_connection(self) -> str:
        """Block until registration completes, then return ``node_id``."""
        await self._connected.wait()
        # _node_id is guaranteed to be set once the event is triggered
        assert self._node_id is not None
        return self._node_id
