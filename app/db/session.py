"""Async SQLAlchemy engine/session setup supporting PostgreSQL 16 and local SQLite."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.db.models import Base

# In-process lock registry for SQLite write serialization during high-concurrency booking storms
_SQLITE_WRITE_LOCKS: dict[str, asyncio.Lock] = {}


def _get_sqlite_lock(key: str) -> asyncio.Lock:
    lock = _SQLITE_WRITE_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _SQLITE_WRITE_LOCKS[key] = lock
    return lock


def create_engine_and_sessionmaker(
    database_url: str,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    is_sqlite = database_url.startswith("sqlite")
    kwargs: dict = {"echo": False, "future": True}
    if is_sqlite:
        kwargs["connect_args"] = {"timeout": 30, "check_same_thread": False}
        if ":memory:" in database_url:
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_size"] = 20
        kwargs["max_overflow"] = 40
        kwargs["pool_pre_ping"] = True

    engine = create_async_engine(database_url, **kwargs)

    if is_sqlite:

        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA busy_timeout=30000;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
                cursor.execute("PRAGMA foreign_keys=ON;")
            finally:
                cursor.close()

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, session_factory


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        yield session


@contextlib.asynccontextmanager
async def booking_concurrency_guard(database_url: str, station_id: str) -> AsyncIterator[None]:
    """Serialize SQLite booking quota mutations cleanly across coroutines & OS processes.

    On PostgreSQL this is a no-op because PostgreSQL row-level `SELECT ... FOR UPDATE`
    plus atomic conditional `UPDATE ... WHERE open_quota > 0` provides lock-safe serialization.
    """
    if not database_url.startswith("sqlite"):
        yield
        return

    # Use one process-level asyncio lock per SQLite DB (SQLite allows one writer at a time)
    # plus an OS file lock if backed by a file so multi-worker uvicorn never collides.
    async_lock = _get_sqlite_lock(database_url)
    async with async_lock:
        file_handle = None
        if ":memory:" not in database_url:
            # Extract file path after sqlite+aiosqlite:///
            raw_path = database_url.split(":///", 1)[-1]
            lock_path = Path(f"{raw_path}.booking.lock")
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            file_handle = open(lock_path, "a+")
            await asyncio.to_thread(fcntl.flock, file_handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if file_handle is not None:
                try:
                    fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)
                finally:
                    file_handle.close()
                    _ = os.getpid()
