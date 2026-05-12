from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INFERNA_",
        env_file=".env",
        extra="ignore",
    )

    database_url: str = "sqlite+aiosqlite:///./data/inferna.db"
    db_echo: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    grpc_port: int = 50051
    cors_origin: str = "http://localhost:5173"
    registration_token: str = "inferna-dev-token"
    log_level: str = "INFO"


def load_settings() -> Settings:
    """Load settings from YAML first, then overlay environment variables.

    YAML config is optional — if the file does not exist or is empty,
    only env vars / defaults are used.
    """
    config_path = Path("config") / "server.yaml"
    kwargs: dict = {}

    if config_path.is_file():
        with config_path.open() as f:
            raw = yaml.safe_load(f) or {}
        for key, value in raw.items():
            settings_key = key.lower()
            kwargs[settings_key] = value

    return Settings(**kwargs)


# Module-level singleton — used by database.py and other modules.
# ``load_settings()`` overlays YAML config on top of env vars and
# defaults, so the YAML file is consulted once at import time.
settings = load_settings()
