"""Authentication middleware for JWT validation on protected routes."""

from __future__ import annotations

import structlog
from jose import JWTError, jwt
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from inferna_server.config import settings

logger = structlog.get_logger()

# Path prefixes that bypass JWT authentication.
# Full path match or prefix match (e.g. /docs/*).
PUBLIC_PATHS: set[str] = {
    "/health",
    "/auth/login",
    "/docs",
    "/openapi.json",
    "/redoc",
}


class AuthMiddleware(BaseHTTPMiddleware):
    """Validates JWT Bearer tokens on all routes except public ones.

    When ``auth_enabled`` is ``False`` the middleware is a no-op — every
    request passes through without validation, and ``request.state.user``
    is NOT set (route handlers that need user info should use the
    ``get_current_user`` dependency which returns a default when auth
    is disabled).

    When enabled, the middleware checks every request against
    ``PUBLIC_PATHS``.  Matching paths pass through untouched; all other
    paths require a valid ``Bearer`` token in the ``Authorization``
    header.  The decoded JWT payload is stored on ``request.state.user``
    for downstream use.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if not settings.auth_enabled:
            return await call_next(request)

        path = request.url.path

        # Public paths pass through without any token check.
        if path in PUBLIC_PATHS:
            return await call_next(request)

        # Also allow any sub-paths under documented public prefixes.
        # e.g. /docs/foo, /docs/bar, etc.
        for public_prefix in PUBLIC_PATHS:
            if public_prefix.endswith("/"):
                # Not currently used, but prepared for future prefix-based rules.
                continue
            # Check if path starts with public_prefix + "/"
            if path.startswith(public_prefix + "/"):
                return await call_next(request)

        # ── Protected path: validate the Bearer token ──────────────────
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing or invalid authorization header"},
            )

        token = auth_header.removeprefix("Bearer ")
        try:
            payload = jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
            )
            request.state.user = payload
        except JWTError:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or expired token"},
            )

        return await call_next(request)
