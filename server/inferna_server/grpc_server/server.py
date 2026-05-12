"""gRPC server for the Inferna cluster control plane.

Provides ``ClusterGrpcServer`` — a wrapper around ``grpc.aio.server()``
that runs alongside the FastAPI HTTP server via the application lifespan.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from uuid import uuid4

import grpc
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from inferna_server.config import Settings
from inferna_server.models.deployment import Deployment
from inferna_server.models.gpu import GPU
from inferna_server.models.metric import MetricSnapshot
from inferna_server.models.node import Node
from inferna_server.proto.cluster_pb2 import (
    Command,
    DeployModelRequest,
    DeployModelResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    LogEntry,
    LogRequest,
    RegisterRequest,
    RegisterResponse,
)
from inferna_server.proto.cluster_pb2_grpc import (
    ControlPlaneServicer,
    add_ControlPlaneServicer_to_server,
)
from inferna_server.services.event_bus import Event, EventBus

logger = structlog.get_logger()


class ControlPlaneServiceImpl(ControlPlaneServicer):
    """Concrete implementation of the ``ControlPlane`` gRPC service.

    Operates on shared state (command queues, log buffers) owned by the
    parent ``ClusterGrpcServer`` and uses a DB session factory for all
    persistence.
    """

    def __init__(
        self,
        config: Settings,
        db_factory: async_sessionmaker[AsyncSession],
        command_queues: dict[str, deque],
        log_buffers: dict[str, deque],
        event_bus: EventBus | None = None,
    ) -> None:
        from inferna_server.services.event_bus import event_bus as _default_event_bus

        self._config = config
        self._db = db_factory
        self._command_queues = command_queues
        self._log_buffers = log_buffers
        self._event_bus = event_bus or _default_event_bus

    # ── Register (unary-stream) ─────────────────────────────────────────

    async def Register(
        self,
        request: RegisterRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncGenerator[RegisterResponse, None]:
        """Validate registration token, upsert node + GPU records, and
        stream back the assigned ``node_id``."""
        # ── Token check ────────────────────────────────────────────────
        if request.registration_token != self._config.registration_token:
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED,
                "Invalid registration token",
            )
            # abort raises, but mypy needs a return
            return

        node_info = request.node_info

        async with self._db() as session:
            # Check for existing node by hostname or IP
            result = await session.execute(
                select(Node).where(
                    (Node.hostname == node_info.hostname) | (Node.ip == node_info.ip)
                )
            )
            existing = result.scalar_one_or_none()

            if existing is not None:
                # Update existing node
                existing.last_seen_at = datetime.now(timezone.utc)
                existing.ip = node_info.ip
                await session.commit()

                await self._event_bus.publish(
                    Event(
                        type="node.update",
                        payload={
                            "node_id": str(existing.id),
                            "hostname": node_info.hostname,
                            "status": "online",
                            "ip": node_info.ip,
                            "action": "re_registered",
                        },
                    )
                )

                logger.info(
                    "node_re_registered",
                    node_id=str(existing.id),
                    hostname=node_info.hostname,
                )

                yield RegisterResponse(
                    node_id=str(existing.id),
                    accepted=True,
                    message="Already registered",
                )
                return

            # ── Create new node ────────────────────────────────────────
            node = Node(
                hostname=node_info.hostname,
                ip=node_info.ip,
                geolocation=node_info.geolocation,
                status="online",
                last_seen_at=datetime.now(timezone.utc),
                registered_at=datetime.now(timezone.utc),
            )
            session.add(node)
            await session.flush()  # ensures node.id is populated

            # ── Create GPU records ─────────────────────────────────────
            for gpu_info in node_info.gpu_info:
                gpu = GPU(
                    node_id=str(node.id),
                    model=gpu_info.model,
                    vram_total_gb=gpu_info.vram_total_gb,
                    vram_used_gb=gpu_info.vram_used_gb,
                    util_percent=gpu_info.util_percent,
                    uuid=gpu_info.uuid,
                )
                session.add(gpu)

            await session.commit()

            await self._event_bus.publish(
                Event(
                    type="node.update",
                    payload={
                        "node_id": str(node.id),
                        "hostname": node_info.hostname,
                        "status": "online",
                        "ip": node_info.ip,
                        "gpu_count": len(node_info.gpu_info),
                        "action": "registered",
                    },
                )
            )

            logger.info(
                "node_registered",
                node_id=str(node.id),
                hostname=node_info.hostname,
            )

            yield RegisterResponse(
                node_id=str(node.id),
                accepted=True,
                message="Registered",
            )

    # ── Heartbeat (unary-unary) ────────────────────────────────────────

    async def Heartbeat(
        self,
        request: HeartbeatRequest,
        context: grpc.aio.ServicerContext,
    ) -> HeartbeatResponse:
        """Update ``last_seen_at``, persist metrics, return pending commands."""
        async with self._db() as session:
            # Update node liveness
            result = await session.execute(select(Node).where(Node.id == request.node_id))
            node = result.scalar_one_or_none()
            if node is not None:
                node.last_seen_at = datetime.now(timezone.utc)

            # Insert metric snapshot if provided
            metrics = request.metrics
            if metrics is not None:
                ts: datetime
                if metrics.timestamp:
                    ts = datetime.fromtimestamp(metrics.timestamp / 1000.0, tz=timezone.utc)
                else:
                    ts = datetime.now(timezone.utc)

                snapshot = MetricSnapshot(
                    node_id=request.node_id,
                    gpu_util_percent=metrics.gpu_util_percent,
                    vram_used_gb=metrics.vram_used_gb,
                    vram_total_gb=metrics.vram_total_gb,
                    cpu_percent=metrics.cpu_percent,
                    ram_used_gb=metrics.ram_used_gb,
                    timestamp=ts,
                )
                session.add(snapshot)

            await session.commit()

        # Publish metric snapshot event
        if metrics is not None:
            await self._event_bus.publish(
                Event(
                    type="node.metric",
                    payload={
                        "node_id": request.node_id,
                        "gpu_util_percent": metrics.gpu_util_percent,
                        "vram_used_gb": metrics.vram_used_gb,
                        "vram_total_gb": metrics.vram_total_gb,
                        "cpu_percent": metrics.cpu_percent,
                        "ram_used_gb": metrics.ram_used_gb,
                    },
                )
            )

        # Pop pending commands from in-memory queue
        pending = self._pop_commands(request.node_id)

        return HeartbeatResponse(
            received=True,
            pending_commands=pending,
        )

    # ── DeployModel (unary-unary) ──────────────────────────────────────

    async def DeployModel(
        self,
        request: DeployModelRequest,
        context: grpc.aio.ServicerContext,
    ) -> DeployModelResponse:
        """Create a ``Deployment`` record and queue a ``DEPLOY_MODEL``
        command for the target node."""
        deployment_id = request.deployment_id or str(uuid4())

        async with self._db() as session:
            deployment = Deployment(
                id=deployment_id,
                model_id=request.model_id,
                node_id=request.node_id,
                status="pending",
                engine_config_json=request.engine_config_json,
            )
            session.add(deployment)
            await session.commit()

        self._queue_command(
            request.node_id,
            "DEPLOY_MODEL",
            f'{{"model_id": "{request.model_id}", '
            f'"deployment_id": "{deployment_id}", '
            f'"hf_repo_id": "{request.hf_repo_id}"}}',
        )

        await self._event_bus.publish(
            Event(
                type="deployment.update",
                payload={
                    "deployment_id": deployment_id,
                    "model_id": request.model_id,
                    "node_id": request.node_id,
                    "status": "pending",
                    "action": "created",
                },
            )
        )

        logger.info(
            "deploy_model_queued",
            node_id=request.node_id,
            model_id=request.model_id,
            deployment_id=deployment_id,
        )

        return DeployModelResponse(accepted=True, status="pending")

    # ── StreamLogs (unary-stream) ──────────────────────────────────────

    async def StreamLogs(
        self,
        request: LogRequest,
        context: grpc.aio.ServicerContext,
    ) -> AsyncGenerator[LogEntry, None]:
        """Server-side streaming of log entries from the in-memory ring
        buffer for a given deployment."""
        entries = list(self._log_buffers.get(request.deployment_id, []))
        for entry in entries:
            yield entry

    # ── Command queue helpers ──────────────────────────────────────────

    def _queue_command(
        self,
        node_id: str,
        command_type: str,
        payload: str = "",
    ) -> None:
        if node_id not in self._command_queues:
            self._command_queues[node_id] = deque(maxlen=100)
        self._command_queues[node_id].append(
            Command(type=command_type, payload=payload, command_id=str(uuid4()))
        )

    def _pop_commands(self, node_id: str) -> list[Command]:
        q = self._command_queues.get(node_id)
        if not q:
            return []
        commands = list(q)
        q.clear()
        return commands


class ClusterGrpcServer:
    """Manages the lifecycle of the gRPC ``ControlPlane`` server.

    Intended to be created and started inside a FastAPI lifespan handler
    so that both HTTP and gRPC servers run on the same event loop.

    Parameters
    ----------
    config:
        Application settings (provides ``grpc_port``, ``registration_token``).
    db_session_factory:
        SQLAlchemy async session maker for database access.
    event_bus:
        Optional event bus for internal pub/sub (not yet implemented).
    """

    def __init__(
        self,
        config: Settings,
        db_session_factory: async_sessionmaker[AsyncSession],
        event_bus: EventBus | None = None,
    ) -> None:
        self._config = config
        self._db_factory = db_session_factory
        self._event_bus = event_bus
        self._server: grpc.aio.Server | None = None

        # Shared mutable state referenced by the servicer
        self._command_queues: dict[str, deque] = {}
        self._log_buffers: dict[str, deque] = defaultdict(lambda: deque(maxlen=1000))

    # ── Lifecycle ──────────────────────────────────────────────────────

    async def start(self) -> None:
        """Create, configure, and start the gRPC server."""
        self._server = grpc.aio.server()

        # Register service implementation
        servicer = self._build_servicer()
        add_ControlPlaneServicer_to_server(servicer, self._server)

        # Enable gRPC reflection for service discovery
        self._enable_reflection()

        # Bind to port and start
        listen_addr = f"0.0.0.0:{self._config.grpc_port}"
        self._server.add_insecure_port(listen_addr)
        await self._server.start()

        logger.info("grpc_server_started", address=listen_addr)

    async def stop(self, grace: float = 5.0) -> None:
        """Gracefully shut down the gRPC server.

        Parameters
        ----------
        grace:
            Seconds to wait for active RPCs to complete before forceful
            shutdown.
        """
        if self._server is not None:
            await self._server.stop(grace)
            logger.info("grpc_server_stopped")

    # ── Internal helpers ───────────────────────────────────────────────

    def _build_servicer(self) -> ControlPlaneServiceImpl:
        return ControlPlaneServiceImpl(
            config=self._config,
            db_factory=self._db_factory,
            command_queues=self._command_queues,
            log_buffers=self._log_buffers,
            event_bus=self._event_bus,
        )

    def _enable_reflection(self) -> None:
        """Register service names for gRPC reflection if the optional
        ``grpcio-reflection`` package is installed."""
        assert self._server is not None, "server must be initialized before reflection"
        try:
            from grpc_reflection.v1alpha import reflection as refl

            service_names = ("inferna.cluster.ControlPlane",)
            refl.enable_server_reflection(service_names, self._server)
            logger.debug("grpc_reflection_enabled", services=service_names)
        except ImportError:
            logger.warning(
                "grpc_reflection not available; "
                "install grpcio-reflection to enable service discovery"
            )

    # ── Public helpers for local usage ─────────────────────────────────

    def queue_command(
        self,
        node_id: str,
        command_type: str,
        payload: str = "",
    ) -> None:
        """Queue a command for a worker node to pick up on its next poll.

        Parameters
        ----------
        node_id:
            The target worker node ID.
        command_type:
            Command type, e.g. ``"DEPLOY_MODEL"`` or ``"UNLOAD_MODEL"``.
        payload:
            JSON-encoded command payload.
        """
        from uuid import uuid4

        from inferna_server.proto.cluster_pb2 import Command

        if node_id not in self._command_queues:
            self._command_queues[node_id] = deque(maxlen=100)
        self._command_queues[node_id].append(
            Command(type=command_type, payload=payload, command_id=str(uuid4()))
        )

    def add_log(
        self,
        deployment_id: str,
        message: str,
        level: str = "INFO",
    ) -> None:
        """Append a ``LogEntry`` to the in-memory ring buffer for a
        deployment."""
        self._log_buffers[deployment_id].append(
            LogEntry(
                deployment_id=deployment_id,
                message=message,
                level=level,
                timestamp=int(time.time() * 1000),
            )
        )
