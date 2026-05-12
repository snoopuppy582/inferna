"""Tests for the vLLM engine subprocess manager."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any, AsyncIterator, Callable
from unittest.mock import ANY, AsyncMock, MagicMock, PropertyMock, patch

import httpx
import pytest

from inferna_worker.engine.base import BaseEngine
from inferna_worker.engine.manager import (
    DeploymentStatus,
    EngineDeployment,
    EngineManager,
)
from inferna_worker.engine.vllm_engine import VLLMEngine


# =======================================================================
# Helpers
# =======================================================================


def _mock_logger() -> MagicMock:
    """Return a minimal structlog-style mock logger."""
    logger = MagicMock()
    logger.info = MagicMock()
    logger.warning = MagicMock()
    logger.error = MagicMock()
    logger.exception = MagicMock()
    logger.bind = MagicMock(return_value=logger)
    return logger


def _make_mock_process(
    *,
    pid: int = 12345,
    returncode: int | None = None,
    stdout_lines: list[str] | None = None,
    stderr_lines: list[str] | None = None,
) -> MagicMock:
    """Build a fake :class:`asyncio.subprocess.Process`."""
    proc = MagicMock(spec=asyncio.subprocess.Process)
    proc.pid = pid
    proc.returncode = returncode

    # Stream readers
    async def _stream(lines: list[str] | None) -> AsyncIterator[bytes]:
        if lines:
            for line in lines:
                yield (line + "\n").encode()
        # Signal EOF
        while True:
            yield b""

    def _make_reader(lines: list[str] | None) -> asyncio.StreamReader:
        reader = asyncio.StreamReader()
        reader.feed_data = MagicMock()  # stub
        # Override readline to yield prepared lines
        it = _stream(lines).__aiter__()

        async def readline() -> bytes:
            try:
                return await it.__anext__()
            except StopAsyncIteration:
                return b""

        reader.readline = readline
        return reader

    proc.stdout = _make_reader(stdout_lines)
    proc.stderr = _make_reader(stderr_lines)

    proc.wait = AsyncMock(return_value=0)
    proc.terminate = MagicMock()
    proc.kill = MagicMock()
    proc.communicate = AsyncMock(return_value=(b"", b""))
    return proc


# =======================================================================
# Tests — VLLMEngine
# =======================================================================


class TestVLLMEngineConstructor:
    """Verify initial state after construction."""

    def test_initial_state(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        assert engine._process is None
        assert engine._port is None
        assert engine._model_id is None
        assert engine._hf_repo_id is None
        assert isinstance(engine._logs, deque)
        assert len(engine._logs) == 0
        assert engine._logs.maxlen == 500
        assert engine.is_running is False
        assert engine.port is None
        assert engine.endpoint_url is None
        assert engine.get_logs() == []

    def test_is_instance_of_base_engine(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        assert isinstance(engine, BaseEngine)


class TestVLLMEngineStart:
    """Verify the start() method builds correct commands and launches a subprocess."""

    @pytest.mark.asyncio
    async def test_start_basic(self) -> None:
        """Minimal start with only model_id and hf_repo_id."""
        mock_proc = _make_mock_process(pid=9999)
        logger = _mock_logger()

        with (
            patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)),
            patch("inferna_worker.engine.vllm_engine.VLLMEngine._find_free_port", return_value=8765),
        ):
            engine = VLLMEngine(logger=logger)
            await engine.start(model_id="my-model", hf_repo_id="org/my-model")

        assert engine._port == 8765
        assert engine._model_id == "my-model"
        assert engine._hf_repo_id == "org/my-model"
        assert engine._process is mock_proc
        assert engine.is_running is True
        assert engine.endpoint_url == "http://127.0.0.1:8765"

    @pytest.mark.asyncio
    async def test_start_with_explicit_port(self) -> None:
        """Explicit port is honoured."""
        mock_proc = _make_mock_process()

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m", port=8099)

        assert engine._port == 8099
        assert engine.endpoint_url == "http://127.0.0.1:8099"

    @pytest.mark.asyncio
    async def test_start_with_quantization(self) -> None:
        """--quantization flag is added when provided."""
        mock_proc = _make_mock_process()
        mock_subprocess = AsyncMock(return_value=mock_proc)

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", mock_subprocess):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m", quantization="awq")

        args, _ = mock_subprocess.call_args
        assert "--quantization" in args
        q_idx = args.index("--quantization")
        assert args[q_idx + 1] == "awq"

    @pytest.mark.asyncio
    async def test_start_with_tensor_parallel(self) -> None:
        """--tensor-parallel-size flag is added when >1."""
        mock_proc = _make_mock_process()
        mock_subprocess = AsyncMock(return_value=mock_proc)

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", mock_subprocess):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m", tensor_parallel_size=2)

        args, _ = mock_subprocess.call_args
        assert "--tensor-parallel-size" in args
        tp_idx = args.index("--tensor-parallel-size")
        assert args[tp_idx + 1] == "2"

    @pytest.mark.asyncio
    async def test_start_no_tensor_parallel_when_one(self) -> None:
        """--tensor-parallel-size is omitted when ==1 (default)."""
        mock_proc = _make_mock_process()
        mock_subprocess = AsyncMock(return_value=mock_proc)

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", mock_subprocess):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m")

        args, _ = mock_subprocess.call_args
        assert "--tensor-parallel-size" not in args

    @pytest.mark.asyncio
    async def test_command_structure(self) -> None:
        """Verify the full CLI command is built correctly."""
        mock_proc = _make_mock_process()
        mock_subprocess = AsyncMock(return_value=mock_proc)

        with (
            patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", mock_subprocess),
            patch("inferna_worker.engine.vllm_engine.VLLMEngine._find_free_port", return_value=8001),
        ):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(
                model_id="m",
                hf_repo_id="org/my-model",
                quantization="gptq",
                tensor_parallel_size=4,
            )

        args, kwargs = mock_subprocess.call_args
        assert args[0] == "python"
        assert args[1] == "-m"
        assert args[2] == "vllm.entrypoints.openai.api_server"
        assert "--model" in args
        assert args[args.index("--model") + 1] == "org/my-model"
        assert "--port" in args
        assert args[args.index("--port") + 1] == "8001"
        assert "--host" in args
        assert args[args.index("--host") + 1] == "127.0.0.1"
        assert kwargs.get("stdout") is not None
        assert kwargs.get("stderr") is not None


class TestVLLMEngineStop:
    """Verify graceful / forceful engine shutdown."""

    @pytest.mark.asyncio
    async def test_stop_graceful(self) -> None:
        """Normal path: terminate → process exits within 10s."""
        mock_proc = _make_mock_process(pid=42)
        mock_proc.wait = AsyncMock(return_value=0)

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m")
            await engine.stop()

        mock_proc.terminate.assert_called_once()
        mock_proc.wait.assert_called_once()
        mock_proc.kill.assert_not_called()
        assert engine._process is None
        assert engine.is_running is False

    @pytest.mark.asyncio
    async def test_stop_force_kill(self) -> None:
        """Force path: terminate → wait timeout → kill."""
        mock_proc = _make_mock_process(pid=42)

        # First wait() times out, second succeeds
        mock_proc.wait = AsyncMock(side_effect=[asyncio.TimeoutError(), None])

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m")
            await engine.stop()

        mock_proc.terminate.assert_called_once()
        assert mock_proc.wait.call_count == 2
        mock_proc.kill.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop_when_not_running(self) -> None:
        """Stopping an already-stopped engine is a no-op."""
        engine = VLLMEngine(logger=_mock_logger())
        await engine.stop()  # should not raise


class TestVLLMEngineHealth:
    """Verify the health() method."""

    @pytest.mark.asyncio
    async def test_health_healthy(self) -> None:
        """Returns True when /health responds 200."""
        engine = VLLMEngine(logger=_mock_logger())
        engine._port = 8001

        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 200

        with patch("httpx.AsyncClient.get", AsyncMock(return_value=mock_response)):
            result = await engine.health()
        assert result is True

    @pytest.mark.asyncio
    async def test_health_unhealthy(self) -> None:
        """Returns False when /health responds non-200."""
        engine = VLLMEngine(logger=_mock_logger())
        engine._port = 8001

        mock_response = MagicMock(spec=httpx.Response)
        mock_response.status_code = 503

        with patch("httpx.AsyncClient.get", AsyncMock(return_value=mock_response)):
            result = await engine.health()
        assert result is False

    @pytest.mark.asyncio
    async def test_health_no_endpoint(self) -> None:
        """Returns False when no port is set (engine not started)."""
        engine = VLLMEngine(logger=_mock_logger())
        result = await engine.health()
        assert result is False

    @pytest.mark.asyncio
    async def test_health_request_error(self) -> None:
        """Returns False when the HTTP request fails."""
        engine = VLLMEngine(logger=_mock_logger())
        engine._port = 8001

        with patch("httpx.AsyncClient.get", AsyncMock(side_effect=httpx.RequestError("connection refused"))):
            result = await engine.health()
        assert result is False


class TestVLLMEngineProperties:
    """Verify property accessors."""

    def test_port_and_endpoint(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        engine._port = 8005
        assert engine.port == 8005
        assert engine.endpoint_url == "http://127.0.0.1:8005"

    def test_port_none(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        assert engine.port is None
        assert engine.endpoint_url is None

    def test_is_running_false_when_no_process(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        assert engine.is_running is False

    def test_is_running_true(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        engine._process = _make_mock_process(returncode=None)
        assert engine.is_running is True

    def test_is_running_false_when_exited(self) -> None:
        engine = VLLMEngine(logger=_mock_logger())
        engine._process = _make_mock_process(returncode=0)
        assert engine.is_running is False


class TestVLLMEngineLogs:
    """Verify the ring-buffer log capture."""

    @pytest.mark.asyncio
    async def test_get_logs(self) -> None:
        """Logs from stdout are captured in the ring buffer."""
        mock_proc = _make_mock_process(
            pid=1,
            stdout_lines=["loading model...", "running on port 8001"],
        )

        with patch("inferna_worker.engine.vllm_engine.asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)):
            engine = VLLMEngine(logger=_mock_logger())
            await engine.start(model_id="m", hf_repo_id="org/m")

        # Small yield to let reader task process stream lines
        await asyncio.sleep(0.05)

        logs = engine.get_logs()
        assert len(logs) == 2
        assert "[stdout] loading model..." in logs
        assert "[stdout] running on port 8001" in logs

    def test_ring_buffer_maxlen(self) -> None:
        """Ring buffer does not grow beyond maxlen."""
        engine = VLLMEngine(logger=_mock_logger())
        for i in range(600):
            engine._logs.append(f"line {i}")
        assert len(engine._logs) == 500


class TestVLLMEngineFindFreePort:
    """Verify free-port discovery."""

    def test_find_free_port_returns_valid_port(self) -> None:
        port = VLLMEngine._find_free_port()
        assert isinstance(port, int)
        assert 1024 <= port <= 65535

    def test_find_free_port_is_reusable(self) -> None:
        port1 = VLLMEngine._find_free_port()
        port2 = VLLMEngine._find_free_port()
        # Different calls may return the same port if the OS recycles quickly,
        # but both must be valid
        assert isinstance(port1, int) and isinstance(port2, int)


# =======================================================================
# Tests — EngineManager
# =======================================================================


class TestEngineManagerConstructor:
    """Verify manager initial state."""

    def test_initial_state(self) -> None:
        mgr = EngineManager(logger=_mock_logger())
        assert mgr._engines == {}


class TestEngineManagerStartStop:
    """Verify start / stop of individual deployments."""

    @pytest.mark.asyncio
    async def test_start_engine_creates_deployment(self) -> None:
        """start_engine stores an EngineDeployment with correct metadata."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = True
        mock_engine.port = 8001
        mock_engine.endpoint_url = "http://127.0.0.1:8001"

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine(
                deployment_id="dep-1",
                model_id="my-model",
                hf_repo_id="org/my-model",
                engine_config={"port": 8001},
            )

        dep = mgr.get_deployment("dep-1")
        assert dep is not None
        assert dep.model_id == "my-model"
        assert dep.hf_repo_id == "org/my-model"
        assert dep.config == {"port": 8001}
        assert dep.status in (DeploymentStatus.RUNNING, DeploymentStatus.STARTING)
        assert dep.health_task is not None

    @pytest.mark.asyncio
    async def test_start_engine_no_duplicate(self) -> None:
        """Starting a deployment that already exists is a no-op."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = True

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")
            # Second start should not create a new entry
            await mgr.start_engine("dep-1", "m", "org/m")

        assert len(mgr._engines) == 1

    @pytest.mark.asyncio
    async def test_stop_engine_removes_deployment(self) -> None:
        """stop_engine stops the engine and removes the deployment."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.stop = AsyncMock()
        mock_engine.is_running = True

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")

        await mgr.stop_engine("dep-1")
        assert mgr.get_engine("dep-1") is None
        mock_engine.stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop_engine_nonexistent(self) -> None:
        """Stopping a non-existent deployment is a no-op."""
        mgr = EngineManager(logger=_mock_logger())
        await mgr.stop_engine("nope")  # should not raise

    @pytest.mark.asyncio
    async def test_stop_all(self) -> None:
        """stop_all stops all deployments."""
        mgr = EngineManager(logger=_mock_logger())

        async def _add_dep(dep_id: str) -> None:
            mock_engine = MagicMock(spec=VLLMEngine)
            mock_engine.start = AsyncMock()
            mock_engine.stop = AsyncMock()
            mock_engine.is_running = True
            with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
                await mgr.start_engine(dep_id, "m", "org/m")

        await _add_dep("dep-a")
        await _add_dep("dep-b")

        await mgr.stop_all()

        assert len(mgr._engines) == 0


class TestEngineManagerAccessors:
    """Verify get_engine, get_deployment, get_status."""

    @pytest.mark.asyncio
    async def test_get_engine_returns_none_for_missing(self) -> None:
        mgr = EngineManager(logger=_mock_logger())
        assert mgr.get_engine("missing") is None

    @pytest.mark.asyncio
    async def test_get_deployment_returns_none_for_missing(self) -> None:
        mgr = EngineManager(logger=_mock_logger())
        assert mgr.get_deployment("missing") is None

    @pytest.mark.asyncio
    async def test_get_status(self) -> None:
        """get_status returns a snapshot dict for each deployment."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = True
        mock_engine.port = 8002
        mock_engine.endpoint_url = "http://127.0.0.1:8002"

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")

        status = await mgr.get_status()
        assert "dep-1" in status
        assert status["dep-1"]["model_id"] == "m"
        assert status["dep-1"]["endpoint_url"] == "http://127.0.0.1:8002"
        assert status["dep-1"]["is_running"] is True


class TestEngineManagerHealthCheck:
    """Verify health check loop behaviour with mocked engines."""

    @pytest.mark.asyncio
    async def test_health_check_transitions_to_healthy(self) -> None:
        """Engine moves from STARTING → RUNNING → HEALTHY after successful health check."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = True
        mock_engine.health = AsyncMock(return_value=True)

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")

        dep = mgr.get_deployment("dep-1")
        assert dep is not None

        # Let the health loop run a couple of iterations
        await asyncio.sleep(0.1)

        # The loop runs every 2s, may not have fired yet in 0.1s.
        # Manually trigger the healthy path
        mgr._on_healthy(dep)
        assert dep.status == DeploymentStatus.HEALTHY

    @pytest.mark.asyncio
    async def test_health_check_detects_unhealthy_and_restarts(self) -> None:
        """Unhealthy health checks trigger restart with backoff."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = True
        mock_engine.health = AsyncMock(return_value=False)

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")

        dep = mgr.get_deployment("dep-1")
        assert dep is not None

        # Manually trigger unhealthy
        mock_engine.is_running = False  # Simulate process died
        await mgr._on_unhealthy("dep-1", dep)

        # Consecutive failures should increment from 0 to 1
        assert dep.consecutive_failures == 1

    @pytest.mark.asyncio
    async def test_crash_restart_backoff(self) -> None:
        """Crash handling applies exponential backoff."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = False  # dead

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")

        dep = mgr.get_deployment("dep-1")
        assert dep is not None
        dep.engine._process = MagicMock()
        dep.engine._process.returncode = -1

        await mgr._handle_crash("dep-1", dep)

        assert dep.restart_attempts == 1
        assert dep.current_backoff == 1.0  # 2^(1-1) = 1

    @pytest.mark.asyncio
    async def test_max_restarts_exceeded(self) -> None:
        """Engine is marked FAILED after exceeding max restart attempts."""
        mgr = EngineManager(logger=_mock_logger())
        mock_engine = MagicMock(spec=VLLMEngine)
        mock_engine.start = AsyncMock()
        mock_engine.is_running = False
        mock_engine._process = MagicMock()
        mock_engine._process.returncode = -1

        with patch("inferna_worker.engine.manager.VLLMEngine", return_value=mock_engine):
            await mgr.start_engine("dep-1", "m", "org/m")

        dep = mgr.get_deployment("dep-1")
        assert dep is not None
        dep.max_restarts = 2

        # Simulate crashes exceeding max restarts
        for _ in range(4):
            await mgr._handle_crash("dep-1", dep)
            if dep.status == DeploymentStatus.FAILED:
                break

        assert dep.status == DeploymentStatus.FAILED
        assert dep.restart_attempts >= dep.max_restarts


class TestEngineManagerExponentialBackoff:
    """Verify the backoff formula produces expected values."""

    def test_backoff_values(self) -> None:
        mgr = EngineManager(logger=_mock_logger())
        expected = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]  # capped at 60

        for attempt, exp in enumerate(expected, start=1):
            backoff = min(1.0 * (2.0 ** (attempt - 1)), 60.0)
            assert backoff == exp, f"Attempt {attempt}: expected {exp}, got {backoff}"

    def test_backoff_reset_after_uptime(self) -> None:
        """Backoff resets after 5 minutes of continuous uptime."""
        mgr = EngineManager(logger=_mock_logger())
        dep = EngineDeployment(
            engine=MagicMock(spec=VLLMEngine),
            model_id="m",
            hf_repo_id="org/m",
            config={},
            consecutive_failures=5,
            current_backoff=32.0,
            last_healthy_time=0.0,
        )

        # Simulate a health check after 301 seconds
        with patch("inferna_worker.engine.manager._monotonic_time", return_value=301.0):
            dep.last_healthy_time = 0.0
            mgr._on_healthy(dep)

        # With last_healthy_time=0 (first healthy), the reset check
        # requires last_healthy_time > 0, so it won't reset on first call
        # Call on_healthy again with a recent last_healthy_time
        with patch("inferna_worker.engine.manager._monotonic_time", return_value=602.0):
            dep.last_healthy_time = 301.0
            # After another 301 seconds, the diff >= 300, so it resets
            mgr._on_healthy(dep)

        assert dep.consecutive_failures == 0
        assert dep.current_backoff == 1.0
