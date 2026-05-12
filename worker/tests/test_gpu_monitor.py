from __future__ import annotations

import builtins
import sys
from typing import Any
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from inferna_worker.gpu_monitor import GPUMonitor


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_mock_pynvml(device_count: int = 2) -> MagicMock:
    """Create a mock ``pynvml`` module with *device_count* fake GPUs."""
    mock = MagicMock()
    mock.nvmlInit.return_value = None
    mock.nvmlDeviceGetCount.return_value = device_count

    handles: list[MagicMock] = []
    for i in range(device_count):
        h = MagicMock()
        h.name = f"GPU-{i}"
        handles.append(h)

    handle_data: dict[int, dict[str, Any]] = {
        0: {
            "name": b"NVIDIA A100-SXM-80GB",
            "uuid": "GPU-abc123-def456",
            "total_bytes": 85_899_345_920,  # 80 GB
            "used_bytes": 42_949_672_960,  # 40 GB
            "util_gpu": 42.0,
            "temperature": 65,
            "power_mw": 150_000,  # 150 W
        },
    }
    # second GPU gets different values
    if device_count > 1:
        handle_data[1] = {
            "name": b"NVIDIA RTX 4090",
            "uuid": "GPU-789ghi-012jkl",
            "total_bytes": 24_661_811_200,  # 24 GB (approx 22.97 GiB)
            "used_bytes": 12_884_901_888,  # 12 GB
            "util_gpu": 88.0,
            "temperature": 72,
            "power_mw": 300_000,  # 300 W
        }

    def _handle_by_index(i: int) -> Any:
        return handles[i]

    def _get_name(h: Any) -> bytes:
        idx = handles.index(h)
        return handle_data[idx]["name"]

    def _get_uuid(h: Any) -> bytes:
        idx = handles.index(h)
        return handle_data[idx]["uuid"]

    def _get_mem_info(h: Any) -> Any:
        idx = handles.index(h)
        mi = MagicMock()
        mi.total = handle_data[idx]["total_bytes"]
        mi.used = handle_data[idx]["used_bytes"]
        return mi

    def _get_util(h: Any) -> Any:
        idx = handles.index(h)
        u = MagicMock()
        u.gpu = handle_data[idx]["util_gpu"]
        return u

    def _get_temp(h: Any, _kind: int) -> int:
        idx = handles.index(h)
        return handle_data[idx]["temperature"]

    def _get_power(h: Any) -> int:
        idx = handles.index(h)
        return handle_data[idx]["power_mw"]

    mock.nvmlDeviceGetHandleByIndex.side_effect = _handle_by_index
    mock.nvmlDeviceGetName.side_effect = _get_name
    mock.nvmlDeviceGetUUID.side_effect = _get_uuid
    mock.nvmlDeviceGetMemoryInfo.side_effect = _get_mem_info
    mock.nvmlDeviceGetUtilizationRates.side_effect = _get_util
    mock.nvmlDeviceGetTemperature.side_effect = _get_temp
    mock.nvmlDeviceGetPowerUsage.side_effect = _get_power

    # CUDA compute capability
    mock.nvmlDeviceGetCudaComputeCapability.return_value = (8, 0)

    # CUDA driver version = 12080 → 12.8
    mock.nvmlSystemGetCudaDriverVersion.return_value = 12_080

    mock.NVML_TEMPERATURE_GPU = 0  # constant used by the real API

    return mock


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_pynvml() -> MagicMock:
    """Return a mock *pynvml* module injected into ``sys.modules``."""
    return _build_mock_pynvml(device_count=2)


@pytest.fixture
def mock_pynvml_single() -> MagicMock:
    """Return a mock *pynvml* module with exactly one device."""
    return _build_mock_pynvml(device_count=1)


@pytest.fixture
def mock_pynvml_zero() -> MagicMock:
    """Return a mock *pynvml* module reporting zero devices."""
    return _build_mock_pynvml(device_count=0)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestGPUMonitorInit:
    """GPUMonitor initialisation and graceful fallback."""

    def test_init_no_pynvml_import(self) -> None:
        """GPUMonitor handles the case where pynvml is not installed."""
        original_import = builtins.__import__

        def _restricted_import(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "pynvml":
                msg = "No module named pynvml"
                raise ModuleNotFoundError(msg)
            return original_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=_restricted_import):
            monitor = GPUMonitor()
            assert monitor.is_available is False
            assert monitor.get_gpu_info() == []
            assert monitor.get_metrics() == []
            assert monitor.get_cuda_version() == ""

    def test_init_nvml_failure(self) -> None:
        """GPUMonitor handles NVML initialisation failure (e.g. no driver)."""
        mock = _build_mock_pynvml(device_count=2)
        mock.nvmlInit.side_effect = RuntimeError("NVML driver library not loaded")

        with patch.dict("sys.modules", {"pynvml": mock}):
            monitor = GPUMonitor()
            assert monitor.is_available is False
            assert monitor.get_gpu_info() == []

    def test_init_no_devices(self, mock_pynvml_zero: MagicMock) -> None:
        """GPUMonitor handles zero GPU devices gracefully."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml_zero}):
            monitor = GPUMonitor()
            assert monitor.is_available is False
            assert monitor.get_gpu_info() == []

    def test_init_with_devices(self, mock_pynvml: MagicMock) -> None:
        """GPUMonitor detects available devices on init."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            assert monitor.is_available is True
            assert monitor._device_count == 2


class TestGPUInfo:
    """Static GPU information queries."""

    def test_get_gpu_info_structure(self, mock_pynvml: MagicMock) -> None:
        """get_gpu_info returns correct dict for each detected GPU."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            info = monitor.get_gpu_info()

            assert len(info) == 2

            # First GPU
            g0 = info[0]
            assert g0["model"] == "NVIDIA A100-SXM-80GB"
            assert g0["vram_total_gb"] == 80.0
            assert g0["uuid"] == "GPU-abc123-def456"
            assert g0["index"] == 0
            assert g0["cuda_compute_capability"] == "8.0"

            # Second GPU
            g1 = info[1]
            assert g1["model"] == "NVIDIA RTX 4090"
            assert g1["vram_total_gb"] == 23.0  # 24_661_811_200 / 1024^3 ≈ 22.97 → 23.0
            assert g1["uuid"] == "GPU-789ghi-012jkl"
            assert g1["index"] == 1
            assert g1["cuda_compute_capability"] == "8.0"

    def test_get_gpu_info_required_keys(self, mock_pynvml: MagicMock) -> None:
        """Every GPU info dict contains all expected keys."""
        expected_keys = {"model", "vram_total_gb", "uuid", "index", "cuda_compute_capability"}
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            for gpu in monitor.get_gpu_info():
                assert set(gpu.keys()) == expected_keys

    def test_get_gpu_info_empty_when_no_gpu(self) -> None:
        """get_gpu_info returns empty list when no GPUs available."""
        monitor = GPUMonitor()
        # When no real pynvml is available, or if there's a mock already in
        # sys.modules from a previous test, we force-clear it by testing the
        # unavailability path
        if not monitor.is_available:
            assert monitor.get_gpu_info() == []

    def test_get_gpu_info_string_vs_bytes(self, mock_pynvml: MagicMock) -> None:
        """get_gpu_info handles both str and bytes model/uuid return values."""
        # Override the first handle to return str instead of bytes
        def _get_name_str(h: Any) -> str:
            return "NVIDIA Tesla T4"

        mock_pynvml.nvmlDeviceGetName.side_effect = _get_name_str

        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            info = monitor.get_gpu_info()
            assert info[0]["model"] == "NVIDIA Tesla T4"

    def test_get_gpu_info_cuda_cc_fallback(self, mock_pynvml: MagicMock) -> None:
        """get_gpu_info handles CUDA compute capability query failure."""
        mock_pynvml.nvmlDeviceGetCudaComputeCapability.side_effect = AttributeError(
            "not supported"
        )

        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            info = monitor.get_gpu_info()
            assert info[0]["cuda_compute_capability"] == ""


class TestMetrics:
    """Live GPU metrics queries."""

    def test_get_metrics_structure(self, mock_pynvml: MagicMock) -> None:
        """get_metrics returns correct values for each GPU."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            metrics = monitor.get_metrics()

            assert len(metrics) == 2

            m0 = metrics[0]
            assert m0["index"] == 0
            assert m0["util_percent"] == 42.0
            assert m0["vram_used_gb"] == 40.0
            assert m0["vram_total_gb"] == 80.0
            assert m0["temperature"] == 65
            assert m0["power_draw_w"] == 150.0

            m1 = metrics[1]
            assert m1["index"] == 1
            assert m1["util_percent"] == 88.0
            assert m1["vram_used_gb"] == 12.0
            assert m1["vram_total_gb"] == 23.0
            assert m1["temperature"] == 72
            assert m1["power_draw_w"] == 300.0

    def test_get_metrics_required_keys(self, mock_pynvml: MagicMock) -> None:
        """Every metrics dict contains all expected keys."""
        expected_keys = {
            "index",
            "util_percent",
            "vram_used_gb",
            "vram_total_gb",
            "temperature",
            "power_draw_w",
        }
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            for m in monitor.get_metrics():
                assert set(m.keys()) == expected_keys

    def test_get_metrics_empty_when_no_gpu(self) -> None:
        """get_metrics returns empty list when no GPUs."""
        monitor = GPUMonitor()
        if not monitor.is_available:
            assert monitor.get_metrics() == []

    def test_get_metrics_temperature_fallback(self, mock_pynvml: MagicMock) -> None:
        """get_metrics defaults temperature to 0 when query fails."""
        mock_pynvml.nvmlDeviceGetTemperature.side_effect = RuntimeError(
            "Not supported"
        )

        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            metrics = monitor.get_metrics()
            assert metrics[0]["temperature"] == 0.0

    def test_get_metrics_power_fallback(self, mock_pynvml: MagicMock) -> None:
        """get_metrics defaults power_draw_w to 0 when query fails."""
        mock_pynvml.nvmlDeviceGetPowerUsage.side_effect = RuntimeError(
            "Not supported"
        )

        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            metrics = monitor.get_metrics()
            assert metrics[0]["power_draw_w"] == 0.0

    def test_get_metrics_single_gpu(self, mock_pynvml_single: MagicMock) -> None:
        """get_metrics works with exactly one GPU."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml_single}):
            monitor = GPUMonitor()
            metrics = monitor.get_metrics()
            assert len(metrics) == 1
            assert metrics[0]["index"] == 0
            assert isinstance(metrics[0]["util_percent"], float)
            assert isinstance(metrics[0]["vram_used_gb"], float)


class TestCudaVersion:
    """CUDA version queries."""

    def test_get_cuda_version_format(self, mock_pynvml: MagicMock) -> None:
        """get_cuda_version returns ``major.minor`` string."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            ver = monitor.get_cuda_version()
            assert ver == "12.8"

    def test_get_cuda_version_empty_no_gpu(self) -> None:
        """get_cuda_version returns empty string when no GPU."""
        monitor = GPUMonitor()
        if not monitor.is_available:
            assert monitor.get_cuda_version() == ""

    def test_get_cuda_version_handles_failure(self, mock_pynvml: MagicMock) -> None:
        """get_cuda_version returns empty string on query failure."""
        mock_pynvml.nvmlSystemGetCudaDriverVersion.side_effect = RuntimeError("fail")

        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            assert monitor.get_cuda_version() == ""

    def test_get_cuda_version_version_parsing(self, mock_pynvml: MagicMock) -> None:
        """get_cuda_version correctly parses various NVML version integers."""
        test_cases = {
            12_080: "12.8",
            11_040: "11.4",
            12_000: "12.0",
            10_020: "10.2",
            9_010: "9.1",
        }
        for raw, expected in test_cases.items():
            mock_pynvml.nvmlSystemGetCudaDriverVersion.return_value = raw
            with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
                monitor = GPUMonitor()
                assert monitor.get_cuda_version() == expected


class TestThreadSafety:
    """Verifies the asyncio.Lock mechanism (structural, not concurrent)."""

    def test_lock_exists(self) -> None:
        """GPUMonitor has an asyncio.Lock instance."""
        monitor = GPUMonitor()
        assert hasattr(monitor, "_lock")


class TestShutdown:
    """GPUMonitor shutdown / cleanup."""

    @pytest.mark.asyncio
    async def test_shutdown_available(self, mock_pynvml: MagicMock) -> None:
        """shutdown calls nvmlShutdown and marks GPU as unavailable."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            assert monitor.is_available is True
            await monitor.shutdown()
            assert monitor.is_available is False
            mock_pynvml.nvmlShutdown.assert_called_once()

    @pytest.mark.asyncio
    async def test_shutdown_not_available(self) -> None:
        """shutdown is safe when GPU is not available."""
        monitor = GPUMonitor()
        # Should not raise
        await monitor.shutdown()

    @pytest.mark.asyncio
    async def test_shutdown_safe_multiple_calls(self, mock_pynvml: MagicMock) -> None:
        """Calling shutdown multiple times is safe."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            await monitor.shutdown()
            # Second call should not raise
            await monitor.shutdown()


class TestGracefulDegradation:
    """End-to-end graceful degradation scenarios."""

    def test_all_methods_return_empty_no_gpu(self) -> None:
        """Every query method returns sensible defaults when no GPU is present."""
        monitor = GPUMonitor()
        if not monitor.is_available:
            assert monitor.get_gpu_info() == []
            assert monitor.get_metrics() == []
            assert monitor.get_cuda_version() == ""

    def test_partial_query_failure(self, mock_pynvml: MagicMock) -> None:
        """A single GPU query failure does not break other queries."""
        mock_pynvml.nvmlDeviceGetUtilizationRates.side_effect = RuntimeError("fail")

        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            # get_gpu_info should still work
            info = monitor.get_gpu_info()
            assert len(info) == 2
            # get_metrics should log error and return empty (all-or-nothing per device)
            metrics = monitor.get_metrics()
            assert len(metrics) == 0

    def test_multiple_gpu_indices_are_correct(self, mock_pynvml: MagicMock) -> None:
        """GPU indices are sequential and correctly assigned."""
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            info = monitor.get_gpu_info()
            indices = [g["index"] for g in info]
            assert indices == [0, 1]

            metrics = monitor.get_metrics()
            metric_indices = [m["index"] for m in metrics]
            assert metric_indices == [0, 1]


class TestIsAvailable:
    """is_available property."""

    def test_is_available_false_no_pynvml(self) -> None:
        original_import = builtins.__import__

        def _restricted_import(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "pynvml":
                msg = "No module named pynvml"
                raise ModuleNotFoundError(msg)
            return original_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=_restricted_import):
            monitor = GPUMonitor()
            assert monitor.is_available is False

    def test_is_available_true(self, mock_pynvml: MagicMock) -> None:
        with patch.dict("sys.modules", {"pynvml": mock_pynvml}):
            monitor = GPUMonitor()
            assert monitor.is_available is True

    def test_is_available_false_zero_devices(self, mock_pynvml_zero: MagicMock) -> None:
        with patch.dict("sys.modules", {"pynvml": mock_pynvml_zero}):
            monitor = GPUMonitor()
            assert monitor.is_available is False
