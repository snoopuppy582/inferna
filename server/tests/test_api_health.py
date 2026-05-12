"""Tests for the server health endpoint ``GET /health``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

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
