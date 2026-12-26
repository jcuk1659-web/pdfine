"""Async SQLite engine and session factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.config import Settings, get_settings
from backend.db.models import Base

_engine = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _migration_path() -> Path:
    return Path(__file__).resolve().parent / "migrations" / "001_init.sql"


async def init_db(settings: Settings | None = None) -> None:
    global _engine, _session_factory
    settings = settings or get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    _engine = create_async_engine(settings.resolved_database_url, future=True)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    async with _engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        sql = _migration_path().read_text(encoding="utf-8")
        for statement in sql.split(";"):
            chunk = statement.strip()
            if chunk:
                await connection.execute(text(chunk))
        await _ensure_payment_columns(connection)
        await _ensure_document_columns(connection)


async def _ensure_document_columns(connection) -> None:
    rows = await connection.execute(text("PRAGMA table_info(documents)"))
    columns = {row[1] for row in rows}
    if "profile" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN profile TEXT NOT NULL DEFAULT 'general'"))
    if "source_lang" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN source_lang TEXT NOT NULL DEFAULT 'auto'"))
    if "target_lang" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN target_lang TEXT NOT NULL DEFAULT 'ru'"))
    if "status" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN status TEXT NOT NULL DEFAULT 'ready'"))
    if "charged_pages" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN charged_pages INTEGER NOT NULL DEFAULT 0"))
    if "job_pages_json" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN job_pages_json TEXT NOT NULL DEFAULT '[]'"))
    if "error_message" not in columns:
        await connection.execute(text("ALTER TABLE documents ADD COLUMN error_message TEXT NOT NULL DEFAULT ''"))


async def _ensure_payment_columns(connection) -> None:
    rows = await connection.execute(text("PRAGMA table_info(payments)"))
    columns = {row[1] for row in rows}
    if "pack_id" not in columns:
        await connection.execute(text("ALTER TABLE payments ADD COLUMN pack_id TEXT NOT NULL DEFAULT ''"))
    if "provider_payment_id" not in columns:
        await connection.execute(text("ALTER TABLE payments ADD COLUMN provider_payment_id TEXT"))
    await connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_provider_payment_id "
            "ON payments (provider_payment_id)"
        )
    )


def session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        raise RuntimeError("База данных ещё не инициализирована.")
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    if _session_factory is None:
        await init_db()
    factory = session_factory()
    async with factory() as session:
        yield session
