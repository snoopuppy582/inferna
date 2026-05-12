"""Tests for the JWT authentication middleware."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

if TYPE_CHECKING:
    pass


# =========================================================================
# Fixtures
# =========================================================================


@pytest_asyncio.fixture
async def auth_app(
    db_session: Any,  # noqa: ANN401
) -> FastAPI:
    """Build a FastAPI app with auth enabled for middleware testing."""
    from inferna_server.api.router import api_router
    from inferna_server.database import get_db as _orig_get_db
    from inferna_server.middleware.auth import AuthMiddleware

    test_app = FastAPI()
    test_app.add_middleware(AuthMiddleware)
    test_app.include_router(api_router)

    async def _override_get_db():  # type: ignore[misc]
        yield db_session

    test_app.dependency_overrides[_orig_get_db] = _override_get_db

    return test_app


@pytest_asyncio.fixture
async def auth_client(auth_app: FastAPI):  # type: ignore[misc]
    """Provide an async client wired to the auth test app."""
    transport = ASGITransport(app=auth_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# =========================================================================
# Helper
# =========================================================================


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# =========================================================================
# Tests
# =========================================================================


class TestAuthMiddleware:
    """Verify the middleware behaviour on protected and public routes."""

    async def test_public_health_works_without_auth(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """``GET /health`` should work without authentication."""
        resp = await auth_client.get("/health")
        assert resp.status_code == 200

    async def test_protected_route_rejects_without_token(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """Protected routes should return 401 without a token."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True

        try:
            resp = await auth_client.get("/api/v1/nodes")
            assert resp.status_code == 401
        finally:
            settings.auth_enabled = _orig

    async def test_protected_route_rejects_invalid_token(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """An invalid JWT should be rejected on protected routes."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True

        try:
            resp = await auth_client.get(
                "/api/v1/nodes",
                headers=_auth_header("invalid-jwt"),
            )
            assert resp.status_code == 401
        finally:
            settings.auth_enabled = _orig

    async def test_protected_route_accepts_valid_token(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """A valid JWT should grant access to protected routes."""
        from inferna_server.api.auth import create_access_token
        from inferna_server.config import settings

        _orig_auth = settings.auth_enabled
        _orig_secret = settings.jwt_secret
        settings.auth_enabled = True
        settings.jwt_secret = "test-secret-key-32-chars!!"

        try:
            token = create_access_token(
                data={"sub": "admin", "role": "admin", "user_id": "test"},
            )

            resp = await auth_client.get(
                "/api/v1/nodes",
                headers=_auth_header(token),
            )
            # 200 means the middleware accepted the token; the endpoint
            # returns an empty list because no nodes are seeded.
            assert resp.status_code == 200
        finally:
            settings.auth_enabled = _orig_auth
            settings.jwt_secret = _orig_secret

    async def test_middleware_disabled_allows_all(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """When auth_enabled is False, all routes work without a token."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = False

        try:
            resp = await auth_client.get("/api/v1/nodes")
            assert resp.status_code == 200
        finally:
            settings.auth_enabled = _orig

    async def test_auth_login_is_public(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """``POST /auth/login`` should be accessible without auth."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        _orig_token = settings.registration_token
        settings.auth_enabled = True
        settings.registration_token = ""

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": ""},
            )
            # Even without auth (public), it returns 403 because
            # registration_token is empty — but NOT 401 (which would
            # indicate middleware rejection).
            assert resp.status_code == 403
        finally:
            settings.auth_enabled = _orig
            settings.registration_token = _orig_token

    async def test_protected_route_returns_detail_on_401(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """401 response includes a descriptive error message."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True

        try:
            resp = await auth_client.get("/api/v1/nodes")
            assert resp.status_code == 401
            detail = resp.json().get("detail", "")
            assert len(detail) > 0
        finally:
            settings.auth_enabled = _orig

    async def test_public_path_prefix_matches(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """Public path prefix matching works (e.g. /docs sub-paths)."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True

        try:
            # /docs/foo should be public (prefix match)
            resp = await auth_client.get("/docs/foo")
            # Should not get 401 from middleware (may get 404 from app)
            assert resp.status_code != 401
        finally:
            settings.auth_enabled = _orig
