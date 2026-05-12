from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="INFERNA_",
        env_file=".env",
        extra="ignore",
    )

    # Server connection
    server_host: str = "localhost"
    server_grpc_port: int = 50051
    registration_token: str = "inferna-dev-token"

    # Node identity
    node_name: str = ""  # auto-detect from hostname if empty

    # Heartbeat / lifecycle
    heartbeat_interval: int = 5  # seconds

    # vLLM port pool
    vllm_port_range_start: int = 8001
    vllm_port_range_end: int = 8100

    # Behaviour
    log_level: str = "INFO"
    data_dir: str = "data"

    @classmethod
    def from_yaml(cls, yaml_path: str = "config/worker.yaml") -> WorkerSettings:
        """Load settings from YAML, falling back to env vars / defaults."""
        path = Path(yaml_path)
        yaml_config: dict = {}
        if path.exists():
            with open(path) as f:
                raw = yaml.safe_load(f)
                if isinstance(raw, dict):
                    yaml_config = raw
        return cls(**yaml_config)
