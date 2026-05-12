"""Alembic environment configuration with async support.

Supports both SQLite (default, for development) and PostgreSQL
(via the ``postgresql+asyncpg://`` scheme) database URLs.

Usage
-----
    cd server
    alembic upgrade head        # uses sqlalchemy.url from alembic.ini
    INFERNA_DATABASE_URL=postgresql+asyncpg://... alembic upgrade head
"""

from __future__ import annotations

import asyncio
import re
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

# Alembic Config object
config = context.config

# Set up logging from alembic.ini
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ── Import declarative base for autogenerate support ──────────────────
from inferna_server.models.base import AsyncBase  # noqa: E402

target_metadata = AsyncBase.metadata


def _patch_url(url: str) -> str:
    """Convert a standard ``postgresql://`` URL to ``postgresql+asyncpg://``.

    SQLAlchemy's async engine requires a driver-specific scheme.
    This helper allows users to pass a plain ``postgresql://`` URL
    (without the ``+asyncpg`` suffix) and have it automatically corrected.
    """
    if re.match(r"^postgresql(?:\\+[a-z]+)?://", url):
        # If already has a driver suffix (e.g. postgresql+asyncpg://), leave it.
        if "+" in url.split("://")[0]:
            return url
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def _get_url() -> str:
    """Get the database URL from the Alembic config.

    Returns a non-optional string, raising a clear error if unset.
    """
    url = config.get_main_option("sqlalchemy.url")
    if url is None:
        raise ValueError(
            "sqlalchemy.url is not set in alembic.ini. "
            "Set it directly or via the INFERNA_DATABASE_URL environment variable."
        )
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL and not a connection,
    so that SQL can be emitted directly as SQL text (e.g. for review).
    """
    url = _patch_url(_get_url())

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    """Create the async engine and run migrations."""
    url = _patch_url(_get_url())

    connectable = create_async_engine(url)

    async with connectable.connect() as connection:
        await connection.run_sync(
            lambda sync_conn: context.configure(
                connection=sync_conn,
                target_metadata=target_metadata,
                compare_type=True,
            )
        )
        await connection.run_sync(lambda sync_conn: context.run_migrations())

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — uses an async engine."""
    asyncio.run(_run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
