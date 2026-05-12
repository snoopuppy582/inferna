"""Tests for application configuration and settings loading.

Covers :class:`~inferna_server.config.Settings` defaults, environment
variable overrides, and YAML config file loading.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from inferna_server.config import Settings, _resolve_jwt_secret, load_settings


class TestSettingsDefaults:
    """Verify default values of the Settings class."""

    def test_default_database_url(self) -> None:
        """Default database URL is SQLite."""
        s = Settings()
        assert s.database_url == "sqlite+aiosqlite:///./data/inferna.db"

    def test_default_host_and_port(self) -> None:
        """Default host is 0.0.0.0 and port is 8000."""
        s = Settings()
        assert s.host == "0.0.0.0"
        assert s.port == 8000

    def test_default_cors_origin(self) -> None:
        """Default CORS origin is localhost:5173."""
        s = Settings()
        assert s.cors_origin == "http://localhost:5173"

    def test_default_auth_settings(self) -> None:
        """Auth is enabled by default with empty token."""
        s = Settings()
        assert s.auth_enabled is True
        assert s.registration_token == ""
        assert s.jwt_algorithm == "HS256"
        assert s.jwt_expire_minutes == 1440

    def test_default_grpc_port(self) -> None:
        """Default gRPC port is 50051."""
        s = Settings()
        assert s.grpc_port == 50051


class TestSettingsOverrides:
    """Verify environment variable and constructor overrides."""

    def test_constructor_override(self) -> None:
        """Settings can be overridden via constructor kwargs."""
        s = Settings(host="10.0.0.1", port=9000)
        assert s.host == "10.0.0.1"
        assert s.port == 9000

    def test_env_var_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """INFERNA_ prefixed env vars override defaults."""
        monkeypatch.setenv("INFERNA_HOST", "192.168.1.1")
        monkeypatch.setenv("INFERNA_PORT", "3000")
        s = Settings()
        assert s.host == "192.168.1.1"
        assert s.port == 3000

    def test_env_var_auth_disabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Auth can be disabled via env var."""
        monkeypatch.setenv("INFERNA_AUTH_ENABLED", "false")
        s = Settings()
        assert s.auth_enabled is False

    def test_env_var_cors_origin(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """CORS origin can be set via env var."""
        monkeypatch.setenv("INFERNA_CORS_ORIGIN", "https://example.com")
        s = Settings()
        assert s.cors_origin == "https://example.com"


class TestJwtSecretResolution:
    """Verify JWT secret auto-generation and overrides."""

    def test_empty_secret_auto_generates(self) -> None:
        """An empty jwt_secret produces a generated secret."""
        secret = _resolve_jwt_secret("")
        assert len(secret) > 0
        assert secret != ""

    def test_custom_secret_preserved(self) -> None:
        """A non-empty jwt_secret is returned as-is."""
        secret = _resolve_jwt_secret("my-custom-secret")
        assert secret == "my-custom-secret"

    def test_settings_auto_generates_jwt_secret(self) -> None:
        """Settings with empty jwt_secret auto-generates one."""
        s = Settings()
        # load_settings() resolves jwt_secret via _resolve_jwt_secret
        resolved = _resolve_jwt_secret(s.jwt_secret)
        assert len(resolved) > 0

    def test_settings_custom_jwt_secret(self) -> None:
        """Settings with a custom jwt_secret preserves it."""
        s = Settings(jwt_secret="explicit-secret")
        resolved = _resolve_jwt_secret(s.jwt_secret)
        assert resolved == "explicit-secret"


class TestLoadSettings:
    """Verify the YAML config loading behaviour."""

    def test_load_settings_returns_settings_instance(self) -> None:
        """load_settings() returns a Settings instance."""
        s = load_settings()
        assert isinstance(s, Settings)

    def test_load_settings_reads_yaml(self) -> None:
        """If config/server.yaml exists, settings are loaded from it."""
        config_path = Path("config") / "server.yaml"
        if not config_path.is_file():
            pytest.skip("config/server.yaml not found")

        s = load_settings()
        # At minimum, defaults should be present
        assert s.host is not None
        assert s.port is not None


class TestSettingsEdgeCases:
    """Edge cases for settings configuration."""

    def test_default_log_level(self) -> None:
        """Default log level is INFO."""
        s = Settings()
        assert s.log_level == "INFO"

    def test_default_admin_password_empty(self) -> None:
        """Default admin_password is empty."""
        s = Settings()
        assert s.admin_password == ""

    def test_env_db_echo(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Database echo can be set via env var."""
        monkeypatch.setenv("INFERNA_DB_ECHO", "true")
        s = Settings()
        assert s.db_echo is True

    def test_env_grpc_port(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """gRPC port can be set via env var."""
        monkeypatch.setenv("INFERNA_GRPC_PORT", "12345")
        s = Settings()
        assert s.grpc_port == 12345

    def test_env_jwt_expire_minutes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """JWT expiry can be set via env var."""
        monkeypatch.setenv("INFERNA_JWT_EXPIRE_MINUTES", "60")
        s = Settings()
        assert s.jwt_expire_minutes == 60
