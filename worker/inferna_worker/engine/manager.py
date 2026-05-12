"""Engine lifecycle manager — tracks, monitors, and restarts inference engines."""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass

from inferna_worker.engine.vllm_engine import VLLMEngine

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_HEALTH_CHECK_INTERVAL: float = 2.0  # seconds
_INITIAL_BACKOFF: float = 1.0  # seconds
_MAX_BACKOFF: float = 60.0  # seconds
_BACKOFF_MULTIPLIER: float = 2.0
_UPTIME_RESET_SECONDS: float = 300.0  # 5 minutes
_DEFAULT_MAX_RESTARTS: int = 5


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


class DeploymentStatus:
    """Possible states for a managed deployment."""

    STARTING = "starting"
    RUNNING = "running"
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    FAILED = "failed"
    STOPPED = "stopped"


@dataclass
class EngineDeployment:
    """Runtime state for a single engine deployment."""

    engine: VLLMEngine
    model_id: str
    hf_repo_id: str
    config: dict

    status: str = DeploymentStatus.STARTING

    # Health tracking
    consecutive_failures: int = 0
    current_backoff: float = _INITIAL_BACKOFF
    restart_attempts: int = 0
    max_restarts: int = _DEFAULT_MAX_RESTARTS
    last_healthy_time: float = 0.0

    # Background tasks
    health_task: asyncio.Task[None] | None = None


# ---------------------------------------------------------------------------
# Manager
# ---------------------------------------------------------------------------


class EngineManager:
    """Manages the lifecycle of one or more :class:`VLLMEngine` instances.

    Responsibilities:
    * Start / stop engines by deployment ID.
    * Run a background health-check loop for each engine.
    * Apply exponential backoff on health failures.
    * Mark a deployment as ``FAILED`` after exceeding the max restart
      attempts.
    """

    def __init__(self, logger) -> None:
        self._logger = logger
        self._engines: dict[str, EngineDeployment] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def start_engine(
        self,
        deployment_id: str,
        model_id: str,
        hf_repo_id: str,
        engine_config: dict | None = None,
    ) -> None:
        """Create a new engine deployment and launch its subprocess.

        Args:
            deployment_id: Unique identifier for this deployment.
            model_id: Internal model identifier.
            hf_repo_id: HuggingFace repository ID.
            engine_config: Optional dict with keys such as ``quantization``,
                ``tensor_parallel_size``, ``port``, and ``max_restarts``.
        """
        if deployment_id in self._engines:
            self._logger.warning("engine_already_exists", deployment_id=deployment_id)
            return

        config = dict(engine_config or {})
        engine = VLLMEngine(logger=self._logger)
        max_restarts = config.pop("max_restarts", _DEFAULT_MAX_RESTARTS)

        deployment = EngineDeployment(
            engine=engine,
            model_id=model_id,
            hf_repo_id=hf_repo_id,
            config=config,
            max_restarts=max_restarts,
        )
        self._engines[deployment_id] = deployment

        await self._do_start(deployment_id, deployment)

    async def stop_engine(self, deployment_id: str) -> None:
        """Stop and remove an engine deployment."""
        deployment = self._engines.pop(deployment_id, None)
        if deployment is None:
            self._logger.warning("engine_not_found", deployment_id=deployment_id)
            return

        # Cancel health check loop
        if deployment.health_task is not None and not deployment.health_task.done():
            deployment.health_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await deployment.health_task

        deployment.status = DeploymentStatus.STOPPED
        await deployment.engine.stop()
        self._logger.info("engine_stopped", deployment_id=deployment_id)

    async def stop_all(self) -> None:
        """Stop every running engine."""
        ids = list(self._engines.keys())
        for dep_id in ids:
            await self.stop_engine(dep_id)

    def get_engine(self, deployment_id: str) -> VLLMEngine | None:
        """Return the engine for *deployment_id*, or ``None``."""
        dep = self._engines.get(deployment_id)
        return dep.engine if dep is not None else None

    def get_deployment(self, deployment_id: str) -> EngineDeployment | None:
        """Return the full deployment record, or ``None``."""
        return self._engines.get(deployment_id)

    async def get_status(self) -> dict[str, dict]:
        """Return a snapshot of all deployments.

        Returns:
            A dict mapping ``deployment_id`` → status info dict.
        """
        result: dict[str, dict] = {}
        for dep_id, dep in self._engines.items():
            result[dep_id] = {
                "model_id": dep.model_id,
                "hf_repo_id": dep.hf_repo_id,
                "status": dep.status,
                "port": dep.engine.port,
                "endpoint_url": dep.engine.endpoint_url,
                "is_running": dep.engine.is_running,
                "consecutive_failures": dep.consecutive_failures,
                "restart_attempts": dep.restart_attempts,
                "max_restarts": dep.max_restarts,
            }
        return result

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    async def _do_start(self, deployment_id: str, dep: EngineDeployment) -> None:
        """Launch engine and start health monitoring."""
        dep.status = DeploymentStatus.STARTING
        self._logger.info(
            "engine_starting",
            deployment_id=deployment_id,
            model_id=dep.model_id,
            hf_repo_id=dep.hf_repo_id,
        )

        try:
            await dep.engine.start(
                model_id=dep.model_id,
                hf_repo_id=dep.hf_repo_id,
                **dep.config,
            )
        except Exception:
            self._logger.exception(
                "engine_start_failed",
                deployment_id=deployment_id,
            )
            dep.status = DeploymentStatus.FAILED
            return

        dep.status = DeploymentStatus.RUNNING

        # Start periodic health checks
        dep.health_task = asyncio.create_task(
            self._health_check_loop(deployment_id, dep),
            name=f"health-{deployment_id}",
        )

    async def _health_check_loop(
        self,
        deployment_id: str,
        dep: EngineDeployment,
    ) -> None:
        """Periodically check engine health, restart on failure with backoff.

        Runs until the deployment is stopped or permanently fails.
        """
        try:
            while deployment_id in self._engines:
                await asyncio.sleep(_HEALTH_CHECK_INTERVAL)

                if not dep.engine.is_running:
                    # Process crashed
                    await self._handle_crash(deployment_id, dep)
                    continue

                healthy = await dep.engine.health()

                if healthy:
                    self._on_healthy(dep)
                else:
                    await self._on_unhealthy(deployment_id, dep)
        except asyncio.CancelledError:
            pass

    def _on_healthy(self, dep: EngineDeployment) -> None:
        """Reset failure tracking on a successful health check."""
        now = _monotonic_time()

        # Reset backoff after continuous uptime
        if dep.last_healthy_time > 0 and (now - dep.last_healthy_time) >= _UPTIME_RESET_SECONDS:
            dep.consecutive_failures = 0
            dep.current_backoff = _INITIAL_BACKOFF

        dep.last_healthy_time = now
        dep.consecutive_failures = 0

        if dep.status in (
            DeploymentStatus.STARTING,
            DeploymentStatus.RUNNING,
            DeploymentStatus.UNHEALTHY,
        ):
            dep.status = DeploymentStatus.HEALTHY

    async def _on_unhealthy(self, deployment_id: str, dep: EngineDeployment) -> None:
        """Handle an unhealthy health check response."""
        dep.consecutive_failures += 1
        dep.status = DeploymentStatus.UNHEALTHY

        self._logger.warning(
            "engine_unhealthy",
            deployment_id=deployment_id,
            consecutive_failures=dep.consecutive_failures,
        )

        # Apply backoff before restart
        backoff = min(
            _INITIAL_BACKOFF * (_BACKOFF_MULTIPLIER ** (dep.consecutive_failures - 1)),
            _MAX_BACKOFF,
        )
        dep.current_backoff = backoff

        await asyncio.sleep(backoff)

        if dep.engine.is_running:
            await dep.engine.stop()

        await self._do_start(deployment_id, dep)

    async def _handle_crash(self, deployment_id: str, dep: EngineDeployment) -> None:
        """Handle a crashed (exited) subprocess."""
        dep.restart_attempts += 1

        self._logger.error(
            "engine_crashed",
            deployment_id=deployment_id,
            restart_attempt=dep.restart_attempts,
            max_restarts=dep.max_restarts,
            returncode=dep.engine._process.returncode if dep.engine._process else None,
        )

        if dep.restart_attempts > dep.max_restarts:
            dep.status = DeploymentStatus.FAILED
            self._logger.error(
                "engine_max_restarts_exceeded",
                deployment_id=deployment_id,
                restart_attempts=dep.restart_attempts,
            )
            return

        # Exponential backoff before restart
        backoff = min(
            _INITIAL_BACKOFF * (_BACKOFF_MULTIPLIER ** (dep.restart_attempts - 1)),
            _MAX_BACKOFF,
        )
        dep.current_backoff = backoff

        self._logger.info(
            "engine_restarting",
            deployment_id=deployment_id,
            backoff_seconds=backoff,
        )

        await asyncio.sleep(backoff)
        await self._do_start(deployment_id, dep)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _monotonic_time() -> float:
    """Return monotonic clock time (seconds)."""
    import time

    return time.monotonic()
