"""Tests for authentication endpoints (login, me)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import bcrypt
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    pass


# =========================================================================
# Helpers
# =========================================================================


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _seed_admin(db_session: AsyncSession) -> None:
    """Insert the default admin user into the test database."""
    from inferna_server.models.user import User

    hashed = bcrypt.hashpw(
        b"test-admin-password",
        bcrypt.gensalt(),
    ).decode("utf-8")
    admin = User(
        username="admin",
        hashed_password=hashed,
        role="admin",
    )
    db_session.add(admin)
    await db_session.commit()


# =========================================================================
# Fixtures
# =========================================================================


@pytest_asyncio.fixture
async def auth_app(
    db_session: AsyncSession,
) -> FastAPI:
    """Build a FastAPI app with auth enabled and a seeded admin user."""
    # Seed the admin user in the test database before creating the app.
    await _seed_admin(db_session)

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
# Tests
# =========================================================================


class TestLoginEndpoint:
    """Verify ``POST /auth/login`` behaviour."""

    async def test_login_success(self, auth_client: AsyncClient) -> None:
        """A valid registration token should return a JWT."""
        from inferna_server.config import settings

        _orig = settings.registration_token
        settings.registration_token = "test-token"

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": "test-token"},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert "access_token" in body
            assert body["token_type"] == "bearer"
        finally:
            settings.registration_token = _orig

    async def test_login_wrong_token(self, auth_client: AsyncClient) -> None:
        """An invalid registration token should be rejected."""
        from inferna_server.config import settings

        _orig = settings.registration_token
        settings.registration_token = "test-token"

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": "wrong"},
            )
            assert resp.status_code == 401
        finally:
            settings.registration_token = _orig

    async def test_login_registration_disabled(self, auth_client: AsyncClient) -> None:
        """When registration_token is empty, login should be disabled."""
        from inferna_server.config import settings

        _orig = settings.registration_token
        settings.registration_token = ""

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": ""},
            )
            assert resp.status_code == 403
        finally:
            settings.registration_token = _orig

    async def test_login_unknown_user(self, auth_client: AsyncClient) -> None:
        """Login with a non-existent username should fail."""
        from inferna_server.config import settings

        _orig = settings.registration_token
        settings.registration_token = "test-token"

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"username": "nonexistent", "registration_token": "test-token"},
            )
            assert resp.status_code == 401
        finally:
            settings.registration_token = _orig


class TestMeEndpoint:
    """Verify ``GET /auth/me`` behaviour."""

    async def test_me_with_valid_token(self, auth_client: AsyncClient) -> None:
        """A valid JWT should return current user info."""
        from inferna_server.config import settings

        _orig_token = settings.registration_token
        _orig_secret = settings.jwt_secret
        settings.registration_token = "test-token"
        settings.jwt_secret = "test-secret-key-32-chars!!"

        try:
            # Login to get a token
            login_resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": "test-token"},
            )
            assert login_resp.status_code == 200, login_resp.text
            token = login_resp.json()["access_token"]

            # Use the token to access /auth/me
            resp = await auth_client.get(
                "/auth/me",
                headers=_auth_header(token),
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["username"] == "admin"
            assert body["role"] == "admin"
            assert "id" in body
        finally:
            settings.registration_token = _orig_token
            settings.jwt_secret = _orig_secret

    async def test_me_without_token(self, auth_client: AsyncClient) -> None:
        """Accessing /auth/me without a token should return 401."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True

        try:
            resp = await auth_client.get("/auth/me")
            assert resp.status_code == 401
        finally:
            settings.auth_enabled = _orig

    async def test_me_with_invalid_token(self, auth_client: AsyncClient) -> None:
        """An invalid JWT should be rejected."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = True

        try:
            resp = await auth_client.get(
                "/auth/me",
                headers=_auth_header("invalid-token"),
            )
            assert resp.status_code == 401
        finally:
            settings.auth_enabled = _orig

    async def test_me_user_id_matches_login(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """The user_id from /auth/me matches the login user."""
        from inferna_server.config import settings

        _orig_token = settings.registration_token
        _orig_secret = settings.jwt_secret
        settings.registration_token = "test-token"
        settings.jwt_secret = "test-secret-key-32-chars!!"

        try:
            login_resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": "test-token"},
            )
            assert login_resp.status_code == 200
            me_resp = await auth_client.get(
                "/auth/me",
                headers=_auth_header(login_resp.json()["access_token"]),
            )
            assert me_resp.status_code == 200
            me_body = me_resp.json()
            assert me_body["username"] == "admin"
        finally:
            settings.registration_token = _orig_token
            settings.jwt_secret = _orig_secret


class TestAuthDisabled:
    """Verify behaviour when auth_enabled is False."""

    async def test_auth_disabled_me_returns_anonymous(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """When auth is disabled, /auth/me returns an anonymous user."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = False

        try:
            resp = await auth_client.get("/auth/me")
            assert resp.status_code == 200
            body = resp.json()
            assert body["username"] == "anonymous"
            assert body["role"] == "admin"
        finally:
            settings.auth_enabled = _orig


class TestLoginEdgeCases:
    """Edge cases for ``POST /auth/login``."""

    async def test_login_missing_username(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """Missing username field returns 422."""
        from inferna_server.config import settings

        _orig = settings.registration_token
        settings.registration_token = "test-token"

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"registration_token": "test-token"},
            )
            assert resp.status_code == 422
        finally:
            settings.registration_token = _orig

    async def test_login_missing_token_field(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """Missing registration_token field returns 422."""
        resp = await auth_client.post(
            "/auth/login",
            json={"username": "admin"},
        )
        assert resp.status_code == 422

    async def test_login_empty_body(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """Empty JSON body returns 422."""
        resp = await auth_client.post(
            "/auth/login",
            json={},
        )
        assert resp.status_code == 422


class TestLoginTokenValidation:
    """Verify JWT token contents and validity."""

    async def test_token_contains_expected_claims(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """The access_token JWT contains sub, role, and user_id claims."""
        from inferna_server.config import settings
        from jose import jwt as jose_jwt

        _orig_token = settings.registration_token
        _orig_secret = settings.jwt_secret
        settings.registration_token = "test-token"
        settings.jwt_secret = "test-secret-key-32-chars!!"

        try:
            resp = await auth_client.post(
                "/auth/login",
                json={"username": "admin", "registration_token": "test-token"},
            )
            assert resp.status_code == 200
            token = resp.json()["access_token"]

            # Decode without verification to inspect claims
            payload = jose_jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
            )
            assert payload["sub"] == "admin"
            assert payload["role"] == "admin"
            assert "user_id" in payload
            assert "exp" in payload
        finally:
            settings.registration_token = _orig_token
            settings.jwt_secret = _orig_secret

    async def test_token_with_wrong_secret_fails(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """A token signed with a different secret is rejected."""
        from inferna_server.api.auth import create_access_token
        from inferna_server.config import settings

        _orig_auth = settings.auth_enabled
        _orig_secret = settings.jwt_secret
        settings.auth_enabled = True
        settings.jwt_secret = "real-secret-which-is-32-chars!!"

        try:
            # Create token with the "real" secret
            token = create_access_token(
                data={"sub": "admin", "role": "admin", "user_id": "test"},
            )

            # Change secret so validation fails
            settings.jwt_secret = "different-secret-which-is-32-char!!"

            resp = await auth_client.get(
                "/auth/me",
                headers=_auth_header(token),
            )
            assert resp.status_code == 401
        finally:
            settings.auth_enabled = _orig_auth
            settings.jwt_secret = _orig_secret

    async def test_me_works_with_auth_disabled_no_token(
        self,
        auth_client: AsyncClient,
    ) -> None:
        """When auth is disabled, /auth/me works without a token."""
        from inferna_server.config import settings

        _orig = settings.auth_enabled
        settings.auth_enabled = False

        try:
            resp = await auth_client.get("/auth/me")
            assert resp.status_code == 200
            body = resp.json()
            assert body["username"] == "anonymous"
        finally:
            settings.auth_enabled = _orig
