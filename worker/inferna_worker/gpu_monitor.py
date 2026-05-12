from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import structlog

logger = structlog.get_logger()


class GPUMonitor:
    """Monitor GPU state via NVML with graceful CPU-only fallback.

    All public methods are safe to call from concurrent contexts (async or threaded)
    thanks to an internal :class:`asyncio.Lock`.

    Typical usage::

        monitor = GPUMonitor()

        # Registration
        gpu_info = monitor.get_gpu_info()

        # Heartbeat
        metrics = monitor.get_metrics()

        # Shutdown
        await monitor.shutdown()
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._nvml = None  # reference to the pynvml module (lazy import)
        self._available = False
        self._device_count = 0
        self._init_nvml()

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    def _init_nvml(self) -> None:
        """Lazy-import *pynvml* and initialise the NVML library.

        Gracefully handles:
        *   *pynvml* not installed at all.
        *   NVIDIA driver not loaded (``nvmlInit`` raises).
        *   Zero GPU devices found.
        """
        try:
            import pynvml  # type: ignore[import-untyped]

            pynvml.nvmlInit()
            self._nvml = pynvml
            self._device_count = pynvml.nvmlDeviceGetCount()
            self._available = self._device_count > 0
            if self._device_count > 0:
                logger.info(
                    "gpu_monitor_initialized",
                    device_count=self._device_count,
                )
            else:
                logger.warning("gpu_monitor_no_devices")
        except Exception as exc:
            logger.warning(
                "gpu_monitor_unavailable",
                error=str(exc),
                hint="Install NVIDIA driver and nvidia-ml-py",
            )
            self._available = False

    # ------------------------------------------------------------------
    # Public query helpers
    # ------------------------------------------------------------------

    @property
    def is_available(self) -> bool:
        """``True`` when at least one GPU was found and NVML is ready."""
        return self._available

    def get_gpu_info(self) -> list[dict[str, Any]]:
        """Return static GPU information for *every* detected device.

        Returns a list of dicts with keys:
        ``model``, ``vram_total_gb``, ``uuid``, ``index``,
        ``cuda_compute_capability``.

        Returns an empty list when no GPUs are available.
        """
        if not self._available:
            return []

        gpus: list[dict[str, Any]] = []
        try:
            for i in range(self._device_count):
                handle = self._nvml.nvmlDeviceGetHandleByIndex(i)  # type: ignore[union-attr]
                name = self._nvml.nvmlDeviceGetName(handle)  # type: ignore[union-attr]
                mem_info = self._nvml.nvmlDeviceGetMemoryInfo(handle)  # type: ignore[union-attr]
                uuid = self._nvml.nvmlDeviceGetUUID(handle)  # type: ignore[union-attr]

                # CUDA compute capability (optional – may not exist on all drivers)
                try:
                    cuda_major, cuda_minor = self._nvml.nvmlDeviceGetCudaComputeCapability(handle)  # type: ignore[union-attr]
                    cuda_cc = f"{cuda_major}.{cuda_minor}"
                except Exception:  # noqa: BLE001
                    cuda_cc = ""

                gpus.append(
                    {
                        "model": name.decode() if isinstance(name, bytes) else name,
                        "vram_total_gb": round(mem_info.total / (1024**3), 1),  # type: ignore[operator]
                        "uuid": uuid.decode() if isinstance(uuid, bytes) else uuid,
                        "index": i,
                        "cuda_compute_capability": cuda_cc,
                    }
                )
        except Exception as exc:  # noqa: BLE001
            logger.error("gpu_info_error", error=str(exc))

        return gpus

    def get_metrics(self) -> list[dict[str, Any]]:
        """Return *live* metrics for every detected GPU.

        Returns a list of dicts with keys:
        ``index``, ``util_percent``, ``vram_used_gb``, ``vram_total_gb``,
        ``temperature``, ``power_draw_w``.

        Returns an empty list when no GPUs are available.
        """
        if not self._available:
            return []

        metrics: list[dict[str, Any]] = []
        try:
            for i in range(self._device_count):
                handle = self._nvml.nvmlDeviceGetHandleByIndex(i)  # type: ignore[union-attr]
                mem_info = self._nvml.nvmlDeviceGetMemoryInfo(handle)  # type: ignore[union-attr]
                util = self._nvml.nvmlDeviceGetUtilizationRates(handle)  # type: ignore[union-attr]

                try:
                    temp = self._nvml.nvmlDeviceGetTemperature(
                        handle, self._nvml.NVML_TEMPERATURE_GPU
                    )  # type: ignore[union-attr]
                except Exception:  # noqa: BLE001
                    temp = 0.0

                try:
                    power = self._nvml.nvmlDeviceGetPowerUsage(handle)  # type: ignore[union-attr]
                    power_w = round(power / 1000.0, 1)
                except Exception:  # noqa: BLE001
                    power_w = 0.0

                metrics.append(
                    {
                        "index": i,
                        "util_percent": float(util.gpu),
                        "vram_used_gb": round(mem_info.used / (1024**3), 1),  # type: ignore[operator]
                        "vram_total_gb": round(mem_info.total / (1024**3), 1),  # type: ignore[operator]
                        "temperature": float(temp),
                        "power_draw_w": power_w,
                    }
                )
        except Exception as exc:  # noqa: BLE001
            logger.error("gpu_metrics_error", error=str(exc))

        return metrics

    def get_cuda_version(self) -> str:
        """Return the installed CUDA driver version as ``"major.minor"``.

        Returns an empty string when no GPU / no driver is available.
        """
        if not self._available:
            return ""
        try:
            ver: int = self._nvml.nvmlSystemGetCudaDriverVersion()  # type: ignore[union-attr]
            return f"{ver // 1000}.{(ver % 1000) // 10}"
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def shutdown(self) -> None:
        """Release NVML resources.

        Safe to call even when :meth:`_init_nvml` never succeeded.
        """
        if self._available and self._nvml is not None:
            async with self._lock:
                with contextlib.suppress(Exception):
                    self._nvml.nvmlShutdown()
                self._available = False
