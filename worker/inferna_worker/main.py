from __future__ import annotations

import asyncio
import contextlib
import signal
import socket
from pathlib import Path

from inferna_worker.config import WorkerSettings
from inferna_worker.gpu_monitor import GPUMonitor
from inferna_worker.grpc_client import ClusterGrpcClient
from inferna_worker.heartbeat import HeartbeatLoop
from inferna_worker.lifecycle import WorkerLifecycle, WorkerState
from inferna_worker.logger import setup_logging


async def main() -> None:
    """Main entry-point for the Inferna worker agent.

    Loads configuration, sets up structured logging, manages the worker
    lifecycle state machine, and runs the top-level async loop until a
    shutdown signal is received.
    """
    # ------------------------------------------------------------------
    # 1. Configuration
    # ------------------------------------------------------------------
    settings = WorkerSettings.from_yaml(str(Path("config/worker.yaml")))

    # ------------------------------------------------------------------
    # 2. Logging
    # ------------------------------------------------------------------
    node_name = settings.node_name or socket.gethostname()
    log = setup_logging(log_level=settings.log_level, node_name=node_name)
    log.info(
        "worker_starting",
        server_host=settings.server_host,
        server_port=settings.server_grpc_port,
    )

    # ------------------------------------------------------------------
    # 3. Lifecycle
    # ------------------------------------------------------------------
    lifecycle = WorkerLifecycle(log)
    shutdown_event = asyncio.Event()

    # ------------------------------------------------------------------
    # 4. Signal handling  (graceful shutdown)
    # ------------------------------------------------------------------
    loop = asyncio.get_running_loop()

    def _on_signal(sig: int) -> None:
        sig_name = signal.Signals(sig).name
        log.info("signal_received", signal=sig_name)
        shutdown_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        # Windows: add_signal_handler is not available; fall back to
        # the less elegant but functional loop.add_reader approach.
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, lambda s=sig: _on_signal(s))

    # ------------------------------------------------------------------
    # 5. Main lifecycle loop
    # ------------------------------------------------------------------
    # Shared resources
    gpu_monitor: GPUMonitor | None = None
    grpc_client: ClusterGrpcClient | None = None
    heartbeat_loop: HeartbeatLoop | None = None

    try:
        log.info("worker_started", node_name=node_name)

        # ------------------------------------------------------------------
        # 5a. GPU Monitor (optional — CPU-only fallback if no NVIDIA GPU)
        # ------------------------------------------------------------------
        gpu_monitor = GPUMonitor()
        if gpu_monitor.is_available:
            log.info("gpu_monitor_available", device_count=len(gpu_monitor.get_gpu_info()))
        else:
            log.info("gpu_monitor_unavailable_running_cpu_only")

        # ------------------------------------------------------------------
        # 5b. Connect & Register  (gRPC)
        # ------------------------------------------------------------------
        lifecycle.transition(WorkerState.CONNECTING)
        grpc_client = ClusterGrpcClient(config=settings, gpu_monitor=gpu_monitor)

        node_id = await grpc_client.connect()
        lifecycle.node_id = node_id
        lifecycle.transition(WorkerState.REGISTERED)
        log.info("registered_with_server", node_id=node_id)

        if shutdown_event.is_set():
            return

        # ------------------------------------------------------------------
        # 5c. Run  (heartbeat loop + vLLM manager)
        # ------------------------------------------------------------------
        lifecycle.transition(WorkerState.RUNNING)
        log.info("worker_running")

        # Start the heartbeat loop as a background task
        heartbeat_loop = HeartbeatLoop(
            config=settings,
            grpc_client=grpc_client,
            gpu_monitor=gpu_monitor,
        )
        asyncio.create_task(
            heartbeat_loop.run(),
            name="heartbeat-loop",
        )

        # TODO(Task 11): vLLM manager

        # Wait for shutdown signal
        await shutdown_event.wait()

        # If the heartbeat loop exited early due to max failures, surface it
        if heartbeat_loop.reconnect_needed:
            log.warning("heartbeat_loop_exited_reconnect_needed")

    except Exception:
        log.exception("unexpected_error")
        raise
    finally:
        # ── Graceful shutdown ────────────────────────────────────────────
        if heartbeat_loop is not None:
            await heartbeat_loop.stop()

        if grpc_client is not None:
            try:
                await grpc_client.disconnect()
            except Exception:
                log.warning("disconnect_error")

        if gpu_monitor is not None:
            try:
                await gpu_monitor.shutdown()
            except Exception:
                log.warning("gpu_shutdown_error")

        await lifecycle.shutdown()
        log.info("worker_exited")
