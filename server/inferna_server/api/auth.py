"""Authentication API endpoints — login and user introspection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException
from jose import jwt
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from inferna_server.api.deps import get_current_user
from inferna_server.config import settings
from inferna_server.database import get_db
from inferna_server.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])
logger = structlog.get_logger()




# ── Pydantic schemas ────────────────────────────────────────────────────


class LoginRequest(BaseModel):
    username: str
    registration_token: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: str
    username: str
    role: str
    created_at: datetime


# ── Helpers ─────────────────────────────────────────────────────────────


def create_access_token(data: dict[str, Any]) -> str:
    """Create a signed JWT with the given claims."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.jwt_expire_minutes,
    )
    to_encode.update({"exp": expire})
    return jwt.encode(
        to_encode,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


# ── Routes ──────────────────────────────────────────────────────────────


@router.post("/login", response_model=LoginResponse)
async def login(
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    """Authenticate with a username and the cluster registration token.

    Returns a signed JWT that must be sent as a ``Bearer`` token in
    subsequent requests.
    """
    if not settings.registration_token:
        logger.warning("registration_token is not configured — login disabled")
        raise HTTPException(status_code=403, detail="Registration is disabled")

    if body.registration_token != settings.registration_token:
        raise HTTPException(status_code=401, detail="Invalid registration token")

    result = await db.execute(select(User).where(User.username == body.username))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or registration token",
        )

    access_token = create_access_token(
        data={
            "sub": user.username,
            "role": user.role,
            "user_id": user.id,
        },
    )

    logger.info("user_logged_in", username=user.username)
    return LoginResponse(access_token=access_token)


@router.get("/me", response_model=UserResponse)
async def me(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> UserResponse:
    """Return information about the currently authenticated user."""
    return UserResponse(
        id=current_user.get("user_id", ""),
        username=current_user.get("sub", ""),
        role=current_user.get("role", ""),
        created_at=datetime.now(timezone.utc),
    )
