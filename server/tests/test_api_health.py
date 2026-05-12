"""Tests for the server health endpoint ``GET /health``."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from httpx import AsyncClient


class TestHealthEndpoint:
    """Verify the basic health check endpoint."""

    async def test_health_returns_ok(self, async_client: AsyncClient) -> None:
        """``GET /health`` should return HTTP 200."""
        resp = await async_client.get("/health")
        assert resp.status_code == 200

    async def test_health_returns_json(self, async_client: AsyncClient) -> None:
        """The response body should be ``{\"status\": \"ok\"}``."""
        resp = await async_client.get("/health")
        body = resp.json()
        assert body == {"status": "ok"}

    async def test_health_response_has_content_type(self, async_client: AsyncClient) -> None:
        """The response should have ``application/json`` content type."""
        resp = await async_client.get("/health")
        assert resp.headers["content-type"] == "application/json"

    async def test_health_works_with_auth_enabled(
        self,
        async_client: AsyncClient,
    ) -> None:
        """Health endpoint works even when auth is enabled."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True
        try:
            resp = await async_client.get("/health")
            assert resp.status_code == 200
            assert resp.json() == {"status": "ok"}
        finally:
            settings.auth_enabled = _orig
