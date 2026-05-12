"""vLLM inference engine — runs the OpenAI-compatible API server as a subprocess."""

from __future__ import annotations

import asyncio
import contextlib
import socket
from collections import deque

import httpx

from inferna_worker.engine.base import BaseEngine


class VLLMEngine(BaseEngine):
    """Manages a vLLM server subprocess.

    * Launches ``python -m vllm.entrypoints.openai.api_server`` as a child
      process via ``asyncio.create_subprocess_exec``.
    * Captures stdout / stderr into an in-memory ring buffer.
    * Exposes a health-check endpoint via HTTP GET ``/health``.
    * Provides graceful shutdown via ``SIGTERM`` → 10 s grace → ``SIGKILL``.
    """

    def __init__(self, logger) -> None:
        self._logger = logger
        self._process: asyncio.subprocess.Process | None = None
        self._port: int | None = None
        self._model_id: str | None = None
        self._hf_repo_id: str | None = None

        # Ring buffer for captured subprocess output
        self._logs: deque[str] = deque(maxlen=500)

        # Background reader tasks
        self._stdout_reader_task: asyncio.Task[None] | None = None
        self._stderr_reader_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def start(
        self,
        model_id: str,
        hf_repo_id: str,
        quantization: str | None = None,
        tensor_parallel_size: int = 1,
        port: int | None = None,
        **kwargs,
    ) -> None:
        """Start the vLLM server as a subprocess.

        Args:
            model_id: Internal deployment identifier.
            hf_repo_id: HuggingFace repository ID to serve.
            quantization: Quantization method (e.g. ``"awq"``, ``"gptq"``).
            tensor_parallel_size: Number of GPUs for tensor parallelism.
            port: TCP port for the HTTP server. Auto-selects a free port if
                ``None``.
        """
        self._model_id = model_id
        self._hf_repo_id = hf_repo_id

        if port is None:
            port = self._find_free_port()

        self._port = port

        # Build command
        cmd_parts = [
            "python",
            "-m",
            "vllm.entrypoints.openai.api_server",
            "--model",
            hf_repo_id,
            "--port",
            str(port),
            "--host",
            "127.0.0.1",
        ]

        if quantization:
            cmd_parts.extend(["--quantization", quantization])

        if tensor_parallel_size > 1:
            cmd_parts.extend(["--tensor-parallel-size", str(tensor_parallel_size)])

        self._logger.info(
            "vllm_starting",
            model_id=model_id,
            hf_repo_id=hf_repo_id,
            port=port,
            quantization=quantization,
            tensor_parallel_size=tensor_parallel_size,
        )

        self._process = await asyncio.create_subprocess_exec(
            *cmd_parts,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        # Launch background readers for stdout / stderr
        self._stdout_reader_task = asyncio.create_task(
            self._read_stream(self._process.stdout, "stdout"),
            name=f"vllm-stdout-{model_id}",
        )
        self._stderr_reader_task = asyncio.create_task(
            self._read_stream(self._process.stderr, "stderr"),
            name=f"vllm-stderr-{model_id}",
        )

        self._logger.info(
            "vllm_started",
            pid=self._process.pid,
            port=port,
        )

    async def stop(self) -> None:
        """Shut down the vLLM subprocess.

        Sends ``SIGTERM``, waits up to 10 seconds, then escalates to
        ``SIGKILL`` if the process is still alive.
        """
        proc = self._process
        if proc is None or proc.returncode is not None:
            self._logger.info("vllm_already_stopped")
            return

        pid = proc.pid
        self._logger.info("vllm_stopping", pid=pid)

        with contextlib.suppress(ProcessLookupError):
            proc.terminate()  # SIGTERM on POSIX, TerminateProcess on Windows

        try:
            await asyncio.wait_for(proc.wait(), timeout=10.0)
        except TimeoutError:
            self._logger.warning("vllm_force_kill", pid=pid)
            with contextlib.suppress(ProcessLookupError):
                proc.kill()  # SIGKILL on POSIX
            await proc.wait()

        # Cancel background reader tasks
        for task in (self._stdout_reader_task, self._stderr_reader_task):
            if task is not None and not task.done():
                task.cancel()

        self._process = None
        self._logger.info("vllm_stopped", pid=pid)

    async def health(self) -> bool:
        """Check vLLM health via HTTP GET ``/health``.

        Returns ``True`` if the endpoint responds with status 200.
        """
        url = self.endpoint_url
        if url is None:
            return False

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{url}/health")
                return resp.status_code == 200
        except (httpx.RequestError, httpx.HTTPStatusError):
            return False

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        """``True`` while the subprocess is alive."""
        return self._process is not None and self._process.returncode is None

    @property
    def port(self) -> int | None:
        return self._port

    @property
    def endpoint_url(self) -> str | None:
        if self._port is None:
            return None
        return f"http://127.0.0.1:{self._port}"

    def get_logs(self) -> list[str]:
        """Return the last *N* lines of captured subprocess output."""
        return list(self._logs)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _read_stream(self, stream: asyncio.StreamReader | None, name: str) -> None:
        """Read lines from *stream* into the ring buffer."""
        if stream is None:
            return
        try:
            while True:
                line = await stream.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace").rstrip("\n")
                self._logs.append(f"[{name}] {decoded}")
        except asyncio.CancelledError:
            pass
        except Exception:
            self._logger.exception("vllm_stream_read_error", stream=name)

    @staticmethod
    def _find_free_port() -> int:
        """Bind to an ephemeral port to find a free one, then release it."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]
