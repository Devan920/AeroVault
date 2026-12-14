from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings
from app.models import Base

logger = logging.getLogger(__name__)


def _prepare_sqlite_directory(database_url: str) -> None:
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        db_path = Path(url.database)
        if not db_path.is_absolute():
            db_path = Path.cwd() / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)


def create_engine_from_url(database_url: str) -> AsyncEngine:
    _prepare_sqlite_directory(database_url)
    is_sqlite = make_url(database_url).get_backend_name() == "sqlite"

    engine_kwargs: dict = {
        "echo": False,
        "pool_pre_ping": not is_sqlite,
    }
    if is_sqlite:
        engine_kwargs["connect_args"] = {"check_same_thread": False}

    engine = create_async_engine(database_url, **engine_kwargs)

    if is_sqlite:
        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            except Exception:
                pass
            cursor.close()

    return engine


settings = get_settings()
engine: AsyncEngine = create_engine_from_url(settings.async_database_url)
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def _get_existing_columns(conn: AsyncConnection, table_name: str) -> set[str]:
    if conn.dialect.name == "sqlite":
        res = await conn.exec_driver_sql(f"PRAGMA table_info({table_name})")
        return {row[1] for row in res.fetchall()}
    res = await conn.exec_driver_sql(
        "SELECT column_name FROM information_schema.columns WHERE table_name = :t",
        {"t": table_name},
    )
    return {row[0] for row in res.fetchall()}


async def _run_non_destructive_migrations(conn: AsyncConnection) -> None:
    """Add missing columns/indexes on existing databases without dropping data."""
    chunk_cols = await _get_existing_columns(conn, "file_chunks")
    if chunk_cols and "webhook_index" not in chunk_cols:
        await conn.exec_driver_sql(
            "ALTER TABLE file_chunks ADD COLUMN webhook_index INTEGER NOT NULL DEFAULT 0"
        )
        logger.info("Migrated file_chunks: added webhook_index column")

    folder_cols = await _get_existing_columns(conn, "folders")
    if folder_cols and "owner_id" not in folder_cols:
        await conn.exec_driver_sql(
            "ALTER TABLE folders ADD COLUMN owner_id VARCHAR(36) REFERENCES users(id) ON DELETE CASCADE"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_folders_owner_id ON folders (owner_id)"
        )
        logger.info("Migrated folders: added owner_id column")

    file_cols = await _get_existing_columns(conn, "files")
    if file_cols and "owner_id" not in file_cols:
        await conn.exec_driver_sql(
            "ALTER TABLE files ADD COLUMN owner_id VARCHAR(36) REFERENCES users(id) ON DELETE CASCADE"
        )
        await conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_files_owner_id ON files (owner_id)"
        )
        logger.info("Migrated files: added owner_id column")


async def init_db(target_engine: AsyncEngine | None = None) -> None:
    db_engine = target_engine or engine
    async with db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _run_non_destructive_migrations(conn)


async def dispose_db(target_engine: AsyncEngine | None = None) -> None:
    db_engine = target_engine or engine
    await db_engine.dispose()


async def get_db() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session
