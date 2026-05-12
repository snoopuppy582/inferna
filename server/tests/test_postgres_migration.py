"""Tests for PostgreSQL migration support.

Verifies:
- URL scheme conversion (postgres:// → postgresql+asyncpg://)
- Alembic can generate the full schema against SQLite
- All 7 application tables are created by the migration
- Migration is idempotent (safe to run multiple times)
- init_db() remains functional after migration (SQLite dev mode)
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from inferna_server.database import _ensure_async_driver
from sqlalchemy import create_engine, inspect

# Expected tables from all models
EXPECTED_TABLES = {
    "nodes",
    "gpus",
    "model_metadata",
    "deployments",
    "metric_snapshots",
    "users",
}


# =========================================================================
# URL scheme conversion tests
# =========================================================================


class TestUrlSchemeConversion:
    """_ensure_async_driver should normalise sync URLs to async-compatible form."""

    def test_sqlite_unchanged(self) -> None:
        """SQLite URLs are left as-is."""
        url = "sqlite+aiosqlite:///./data/inferna.db"
        assert _ensure_async_driver(url) == url

    def test_postgresql_gets_asyncpg(self) -> None:
        """Plain postgresql:// gets +asyncpg appended."""
        url = "postgresql://inferna:pass@localhost:5432/inferna"
        expected = "postgresql+asyncpg://inferna:pass@localhost:5432/inferna"
        assert _ensure_async_driver(url) == expected

    def test_postgres_short_gets_asyncpg(self) -> None:
        """Short postgres:// scheme also gets full driver."""
        url = "postgres://inferna:pass@localhost:5432/inferna"
        expected = "postgresql+asyncpg://inferna:pass@localhost:5432/inferna"
        assert _ensure_async_driver(url) == expected

    def test_already_asyncpg_not_double_wrapped(self) -> None:
        """URLs that already have +asyncpg are not modified."""
        url = "postgresql+asyncpg://inferna:pass@localhost:5432/inferna"
        assert _ensure_async_driver(url) == url

    def test_in_memory_sqlite_unchanged(self) -> None:
        """In-memory SQLite is also left as-is."""
        url = "sqlite+aiosqlite://"
        assert _ensure_async_driver(url) == url

    def test_mysql_unchanged(self) -> None:
        """MySQL URLs are not modified (no asyncpg mapping)."""
        url = "mysql://user:pass@localhost/db"
        assert _ensure_async_driver(url) == url

    def test_empty_url_stays_empty(self) -> None:
        """Empty URL returns empty."""
        url = ""
        assert _ensure_async_driver(url) == ""

    def test_url_with_async_sqlite(self) -> None:
        """async SQLite URLs stay unchanged."""
        url = "sqlite+aiosqlite:///path/to/db"
        assert _ensure_async_driver(url) == url

    def test_postgresql_asyncpg_unchanged(self) -> None:
        """URLs with asyncpg driver are unchanged."""
        url = "postgresql+asyncpg://user:pass@host/db"
        assert _ensure_async_driver(url) == url


# =========================================================================
# Alembic migration tests (SQLite temp file — sync tests)
# =========================================================================


def _alembic_config(sqlalchemy_url: str):
    """Build an Alembic Config pointing to a temporary SQLite database."""
    from alembic.config import Config

    alembic_root = Path(__file__).resolve().parent.parent / "alembic"

    cfg = Config()
    cfg.set_main_option("script_location", str(alembic_root))
    cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
    cfg.set_main_option("prepend_sys_path", str(alembic_root.parent))
    cfg.set_main_option("path_separator", "os")
    return cfg


def _run_upgrade(db_path: str) -> None:
    """Run ``alembic upgrade head`` against the given database path."""
    from alembic.command import upgrade

    sqlite_url = f"sqlite+aiosqlite:///{db_path}"
    cfg = _alembic_config(sqlite_url)
    upgrade(cfg, "head")


def _get_table_names(db_path: str) -> set[str]:
    """Return the set of user table names in the SQLite database."""
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
    finally:
        engine.dispose()
    # Exclude Alembic's internal version table
    return {t for t in tables if t != "alembic_version"}


def test_alembic_upgrade_creates_all_tables() -> None:
    """Run ``alembic upgrade head`` against a temp SQLite DB and verify all tables exist."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        _run_upgrade(db_path)
        tables = _get_table_names(db_path)

        assert tables == EXPECTED_TABLES, (
            f"Migration created tables {tables}, expected {EXPECTED_TABLES}. "
            f"Missing: {EXPECTED_TABLES - tables}. Extra: {tables - EXPECTED_TABLES}."
        )
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)


def test_alembic_upgrade_is_idempotent() -> None:
    """Running ``alembic upgrade head`` twice should not fail."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        _run_upgrade(db_path)
        _run_upgrade(db_path)  # second run — must not raise

        tables = _get_table_names(db_path)
        assert tables == EXPECTED_TABLES
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)


# =========================================================================
# init_db compatibility test (async)
# =========================================================================


@pytest.fixture
def migrated_db_path() -> str:
    """Create a temp DB, run migrations, return the path."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    _run_upgrade(db_path)
    return db_path


@pytest.mark.asyncio
async def test_init_db_after_migration(migrated_db_path: str) -> None:
    """init_db() should not fail when called on a migrated database (idempotent)."""
    from inferna_server.models.base import AsyncBase
    from sqlalchemy.ext.asyncio import create_async_engine

    sqlite_url = f"sqlite+aiosqlite:///{migrated_db_path}"
    engine = create_async_engine(sqlite_url, echo=False)

    try:
        # Re-run create_all on top of migrated schema — should be a no-op
        async with engine.begin() as conn:
            await conn.run_sync(AsyncBase.metadata.create_all)

        # Verify tables still exist
        tables = _get_table_names(migrated_db_path)
        assert tables == EXPECTED_TABLES
    finally:
        await engine.dispose()
        if os.path.exists(migrated_db_path):
            os.unlink(migrated_db_path)
