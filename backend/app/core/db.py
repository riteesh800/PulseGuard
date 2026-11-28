"""Database engine, session factories, and declarative base."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


@lru_cache
def get_async_engine() -> AsyncEngine:
    """Create and cache the async SQLAlchemy engine."""
    settings = get_settings()
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if not _is_sqlite(settings.database_url):
        kwargs["pool_size"] = settings.db_pool_size
        kwargs["max_overflow"] = settings.db_max_overflow
    return create_async_engine(settings.database_url, **kwargs)


@lru_cache
def get_async_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return async sessionmaker bound to the cached async engine."""
    return async_sessionmaker(
        bind=get_async_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
    )


@lru_cache
def get_sync_engine() -> Engine:
    """Create and cache the sync SQLAlchemy engine for scheduler and Celery workers."""
    settings = get_settings()
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if not _is_sqlite(settings.sync_database_url):
        kwargs["pool_size"] = settings.db_pool_size
        kwargs["max_overflow"] = settings.db_max_overflow
    return create_engine(settings.sync_database_url, **kwargs)


@lru_cache
def get_sync_sessionmaker() -> sessionmaker[Session]:
    """Return sync sessionmaker for worker and scheduler processes."""
    return sessionmaker(
        bind=get_sync_engine(),
        class_=Session,
        expire_on_commit=False,
    )


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    session_factory = get_async_sessionmaker()
    async with session_factory() as session:
        yield session
