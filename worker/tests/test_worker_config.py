from __future__ import annotations

from pathlib import Path

import pytest

from inferna_worker.config import WorkerSettings
from inferna_worker.lifecycle import WorkerLifecycle, WorkerState
from inferna_worker.logger import setup_logging


class TestWorkerSettings:
    """Verify that WorkerSettings loads defaults and respects env vars."""

    def test_defaults(self) -> None:
        settings = WorkerSettings()
        assert settings.server_host == "localhost"
        assert settings.server_grpc_port == 50051
        assert settings.registration_token == "inferna-dev-token"
        assert settings.node_name == ""
        assert settings.heartbeat_interval == 5
        assert settings.vllm_port_range_start == 8001
        assert settings.vllm_port_range_end == 8100
        assert settings.log_level == "INFO"
        assert settings.data_dir == "data"

    def test_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("INFERNA_SERVER_HOST", "10.0.0.1")
        monkeypatch.setenv("INFERNA_SERVER_GRPC_PORT", "9999")
        monkeypatch.setenv("INFERNA_NODE_NAME", "test-node")
        monkeypatch.setenv("INFERNA_LOG_LEVEL", "DEBUG")

        settings = WorkerSettings()
        assert settings.server_host == "10.0.0.1"
        assert settings.server_grpc_port == 9999
        assert settings.node_name == "test-node"
        assert settings.log_level == "DEBUG"
        # leave one default in place
        assert settings.heartbeat_interval == 5

    def test_from_yaml_missing_file(self) -> None:
        """from_yaml should fall back to env/defaults when the file does not exist."""
        settings = WorkerSettings.from_yaml("nonexistent.yaml")
        assert settings.server_host == "localhost"

    def test_from_yaml_uses_provided_values(self, tmp_path: Path) -> None:
        yaml_path = tmp_path / "worker.yaml"
        yaml_path.write_text("server_host: 192.168.1.1\nnode_name: yaml-node\n")
        settings = WorkerSettings.from_yaml(str(yaml_path))
        assert settings.server_host == "192.168.1.1"
        assert settings.node_name == "yaml-node"


class TestWorkerLifecycle:
    """Verify WorkerLifecycle state machine."""

    def test_initial_state(self) -> None:
        log = setup_logging(log_level="CRITICAL")
        lc = WorkerLifecycle(log)
        assert lc.state == WorkerState.INIT

    def test_transition(self) -> None:
        log = setup_logging(log_level="CRITICAL")
        lc = WorkerLifecycle(log)
        lc.transition(WorkerState.CONNECTING)
        assert lc.state == WorkerState.CONNECTING
        lc.transition(WorkerState.REGISTERED)
        assert lc.state == WorkerState.REGISTERED

    @pytest.mark.asyncio
    async def test_shutdown(self) -> None:
        log = setup_logging(log_level="CRITICAL")
        lc = WorkerLifecycle(log)
        assert lc.state == WorkerState.INIT
        await lc.shutdown()
        assert lc.state == WorkerState.STOPPED

    def test_node_id_binds_logger(self) -> None:
        log = setup_logging(log_level="CRITICAL")
        lc = WorkerLifecycle(log)
        assert lc.node_id is None
        lc.node_id = "node-42"
        assert lc.node_id == "node-42"
