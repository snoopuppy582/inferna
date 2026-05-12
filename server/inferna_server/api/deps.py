"""FastAPI dependencies for authentication."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from inferna_server.config import settings


async def get_current_user(request: Request) -> dict[str, Any]:
    """Return the current authenticated user from the request state.

    The ``AuthMiddleware`` decodes the JWT and sets
    ``request.state.user`` before protected route handlers are called,
    so this dependency simply reads that value.

    When ``auth_enabled`` is ``False`` a default anonymous admin user is
    returned so that routes work seamlessly during development.
    """
    if not settings.auth_enabled:
        return {"sub": "anonymous", "role": "admin"}

    user: dict[str, Any] | None = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user
