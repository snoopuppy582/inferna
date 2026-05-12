from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from inferna_server.config import settings

async_engine = create_async_engine(
    settings.database_url,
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
