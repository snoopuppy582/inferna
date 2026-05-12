import re
from collections.abc import AsyncGenerator

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.config import settings


def _ensure_async_driver(url: str) -> str:
    """Ensure the database URL uses an async-compatible driver scheme.

    SQLAlchemy's async engine requires a driver-specific prefix.
    This helper converts common sync-style URLs:
        postgresql://   → postgresql+asyncpg://
        postgres://     → postgresql+asyncpg://
    SQLite URLs are left unchanged (aiosqlite is already the driver).
    """
    if re.match(r"^postgres(?:ql)?://", url):
        return url.replace("postgres://", "postgresql+asyncpg://", 1).replace(
            "postgresql://", "postgresql+asyncpg://", 1
        )
    return url


_database_url = _ensure_async_driver(settings.database_url)
async_engine = create_async_engine(
    _database_url,
    echo=settings.db_echo,
)

async_session = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async database session."""
    async with async_session() as session:
        yield session


async def init_db() -> None:
    """Create all tables defined by the ORM models.

    Safe to call multiple times — ``CREATE IF NOT EXISTS`` semantics
    are handled by SQLAlchemy metadata.
    """
    from inferna_server.models.base import AsyncBase  # noqa: F811

    async with async_engine.begin() as conn:
        await conn.run_sync(AsyncBase.metadata.create_all)

    # ── Bootstrap admin user ───────────────────────────────────────────
    await _ensure_admin_user()


async def _ensure_admin_user() -> None:
    """Create the default ``admin`` user if no users exist yet.

    The password is taken from ``settings.admin_password``; if that value
    is empty a random password is generated and logged.
    """
    import secrets

    import bcrypt

    from inferna_server.models.user import User
    logger = structlog.get_logger()

    async with async_session() as session:
        result = await session.execute(select(User).limit(1))
        if result.scalar_one_or_none() is not None:
            return  # Users already exist, nothing to do.

        admin_password = settings.admin_password or secrets.token_urlsafe(16)
        hashed = bcrypt.hashpw(
            admin_password.encode("utf-8"),
            bcrypt.gensalt(),
        ).decode("utf-8")
        admin = User(
            username="admin",
            hashed_password=hashed,
            role="admin",
        )
        session.add(admin)
        await session.commit()

        logger.info(
            "admin_user_created",
            username="admin",
            password_generated=not bool(settings.admin_password),
        )
        if not settings.admin_password:
            logger.warning(
                "admin_password_not_configured",
                _password=admin_password,
                message=(
                    "Admin password not configured via INFERNA_ADMIN_PASSWORD. "
                    f"Auto-generated password: {admin_password}. "
                    "Set INFERNA_ADMIN_PASSWORD in your environment to control this."
                ),
            )
