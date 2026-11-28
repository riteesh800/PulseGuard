"""Shared Pytest fixtures supporting both local SQLite/fakeredis and CI PostgreSQL/Redis."""

from __future__ import annotations

import os
import socket
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

import fakeredis
import fakeredis.aioredis
import pytest
import redis
import redis.asyncio as aioredis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

import app.core.db as db_module
import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.db import Base
from app.main import create_app
from app.services.notifications import CONSOLE_NOTIFICATION_LOG
from app.workers.celery_app import celery_app


@pytest.fixture
def test_db_urls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    """Configure an isolated test database (PostgreSQL in CI if set, otherwise SQLite)."""
    pg_async_url = os.getenv("TEST_ASYNC_DATABASE_URL")
    pg_sync_url = os.getenv("TEST_SYNC_DATABASE_URL")

    if pg_async_url and pg_sync_url:
        async_url, sync_url = pg_async_url, pg_sync_url
    else:
        db_file = tmp_path / "pulseguard_test.db"
        async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
        sync_url = f"sqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", async_url)
    monkeypatch.setenv("SYNC_DATABASE_URL", sync_url)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("SSRF_ALLOWED_INTERNAL_HOSTS", "demo-target")
    monkeypatch.setenv("METRICS_AUTH_TOKEN", "test-metrics-token-12345")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-chars-long")
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", "")

    if os.getenv("TEST_REDIS_URL"):
        monkeypatch.setenv("REDIS_URL", os.environ["TEST_REDIS_URL"])
        monkeypatch.setenv("CELERY_BROKER_URL", os.environ["TEST_REDIS_URL"])
        monkeypatch.setenv("CELERY_RESULT_BACKEND", os.environ["TEST_REDIS_URL"])

    get_settings.cache_clear()
    db_module.get_async_engine.cache_clear()
    db_module.get_async_sessionmaker.cache_clear()
    db_module.get_sync_engine.cache_clear()
    db_module.get_sync_sessionmaker.cache_clear()

    sync_engine = create_engine(sync_url, future=True)
    if pg_sync_url:
        # Clean rows between tests when running against shared CI PostgreSQL
        with sync_engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE'))
    else:
        Base.metadata.create_all(sync_engine)
    sync_engine.dispose()

    return async_url, sync_url


@pytest.fixture
def mock_public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve test public domains deterministically without external network DNS."""
    real_getaddrinfo = socket.getaddrinfo

    def _fake_getaddrinfo(
        host: str | bytes | None,
        port: str | int | None,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple[str, int]]]:
        host_str = host.decode() if isinstance(host, bytes) else str(host or "")
        lowered = host_str.lower()
        port_num = int(port) if port is not None else 80
        public_domains = {
            "example.com",
            "api.example.com",
            "hooks.slack.com",
            "discord.com",
            "public.example.org",
        }
        if lowered in public_domains:
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("93.184.216.34", port_num),
                )
            ]
        if lowered == "demo-target":
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("172.20.0.10", port_num),
                )
            ]
        if lowered == "nonexistent.invalid":
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        return real_getaddrinfo(host, port, family, type, proto, flags)  # type: ignore[return-value]

    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo)


@pytest.fixture
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> object:
    """Use real Redis when TEST_REDIS_URL is configured (CI), else isolated fakeredis."""
    test_redis_url = os.getenv("TEST_REDIS_URL")
    if test_redis_url:
        real_sync = redis.Redis.from_url(test_redis_url)
        real_async = aioredis.from_url(test_redis_url)
        real_sync.flushdb()
        monkeypatch.setattr("app.api.health.aioredis.from_url", lambda *_a, **_kw: real_async)
        monkeypatch.setattr(
            "app.workers.scheduler.redis.Redis.from_url", lambda *_a, **_kw: real_sync
        )
        return real_sync

    server = fakeredis.FakeServer()
    sync_client = fakeredis.FakeRedis(server=server)
    async_client = fakeredis.aioredis.FakeRedis(server=server)
    monkeypatch.setattr("app.api.health.aioredis.from_url", lambda *_a, **_kw: async_client)
    monkeypatch.setattr(
        "app.workers.scheduler.redis.Redis.from_url", lambda *_a, **_kw: sync_client
    )
    return sync_client


@pytest.fixture
async def async_client(
    test_db_urls: tuple[str, str],
    mock_public_dns: None,
    fake_redis: object,
) -> AsyncGenerator[AsyncClient, None]:
    """Yield an HTTPX AsyncClient wired to the FastAPI app and isolated test DB."""
    async_url, _sync_url = test_db_urls
    CONSOLE_NOTIFICATION_LOG.clear()
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True

    engine = create_async_engine(async_url)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_maker() as session:
            yield session

    app.dependency_overrides[db_module.get_db] = _override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    await engine.dispose()
    celery_app.conf.task_always_eager = False


@pytest.fixture
def sync_session(test_db_urls: tuple[str, str]) -> Iterator[Session]:
    """Provide a synchronous SQLAlchemy session for worker/scheduler/service tests."""
    _async_url, sync_url = test_db_urls
    engine = create_engine(sync_url, future=True)
    factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
    with factory() as session:
        yield session
    engine.dispose()
