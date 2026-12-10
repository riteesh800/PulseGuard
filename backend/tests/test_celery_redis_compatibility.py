"""Regression tests for Celery/Kombu/redis-py compatibility and queue dispatch."""

from __future__ import annotations

import importlib.metadata as metadata
import os
import tomllib
import uuid
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import fakeredis
import httpx
import pytest
import redis
import respx
from celery.backends.redis import RedisBackend
from httpx import AsyncClient
from kombu import Connection, pools
from kombu.transport.redis import Channel
from packaging.requirements import Requirement
from packaging.version import Version
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.metrics import QUEUE_DEPTH, QUEUE_HEALTHY
from app.core.security import hash_password
from app.models.monitor import Monitor, MonitorCheck
from app.models.user import User
from app.workers.celery_app import celery_app
from app.workers.scheduler import dispatch_due_monitors, update_queue_metrics

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _reset_celery_pools() -> None:
    pools.reset()
    celery_app.amqp._producer_pool = None
    celery_app._pool = None


def _enter_kombu_redis_env(stack: ExitStack) -> redis.Redis[Any]:
    """Wire Celery/Kombu to real CI Redis when configured, else FakeRedis via real _get_client."""
    # Ensure pooled Kombu connections/channels are recreated under the test environment
    _reset_celery_pools()
    stack.callback(_reset_celery_pools)

    test_redis_url = os.getenv("TEST_REDIS_URL")
    if test_redis_url:
        client: redis.Redis[Any] = redis.Redis.from_url(test_redis_url)
        client.flushdb()
        stack.callback(client.close)
        return client

    server = fakeredis.FakeServer()
    fake_client = fakeredis.FakeRedis(server=server)
    orig_channel_get_client = Channel._get_client
    orig_backend_get_client = RedisBackend._get_client

    def _checked_channel_get_client(self: Channel) -> Any:
        # Must invoke Kombu's real version check (raises VersionMismatch on incompatible redis-py)
        client_cls = orig_channel_get_client(self)
        assert client_cls is redis.Redis
        return lambda **_kwargs: fake_client

    def _checked_backend_get_client(self: RedisBackend) -> Any:
        client_cls = orig_backend_get_client(self)
        assert client_cls is redis.Redis
        return lambda **_kwargs: fake_client

    stack.enter_context(patch.object(Channel, "_get_client", _checked_channel_get_client))
    stack.enter_context(patch.object(RedisBackend, "_get_client", _checked_backend_get_client))
    stack.enter_context(
        patch("app.workers.scheduler.redis.Redis.from_url", lambda *_args, **_kwargs: fake_client)
    )
    return fake_client


def test_pyproject_and_installed_packages_keep_celery_kombu_redis_compatible() -> None:
    """Ensure pyproject.toml pins and installed metadata prevent Kombu/redis-py VersionMismatch."""
    pyproject = tomllib.loads((BACKEND_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    deps: list[str] = pyproject["project"]["dependencies"]

    assert any(dep.startswith("celery[redis]==") for dep in deps), (
        "celery must include the [redis] extra in pyproject.toml"
    )
    assert any(dep.startswith("kombu==") for dep in deps), (
        "kombu must be explicitly pinned in pyproject.toml to prevent drift"
    )
    assert any(dep.startswith("redis==") for dep in deps), (
        "redis must be explicitly pinned in pyproject.toml"
    )

    assert redis.VERSION >= (6, 1, 0)

    installed = {
        "redis": Version(metadata.version("redis")),
        "kombu": Version(metadata.version("kombu")),
        "celery": Version(metadata.version("celery")),
        "packaging": Version(metadata.version("packaging")),
    }
    for dist_name in ("celery", "kombu"):
        for req_str in metadata.requires(dist_name) or ():
            req = Requirement(req_str)
            if req.marker and not req.marker.evaluate({"extra": "redis"}):
                continue
            pkg_name = req.name.lower()
            if pkg_name in installed and req.specifier:
                assert req.specifier.contains(installed[pkg_name]), (
                    f"{dist_name} requirement {req_str!r} is not satisfied by "
                    f"{pkg_name}=={installed[pkg_name]}"
                )


def test_kombu_redis_transport_channel_initializes_without_version_mismatch() -> None:
    """Instantiating Kombu's Redis transport channel must succeed with the installed redis-py."""
    broker_url = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/0")
    with ExitStack() as stack:
        if not os.getenv("TEST_REDIS_URL"):
            stack.enter_context(patch.object(redis.Redis, "ping", return_value=True))
        with Connection(broker_url) as conn:
            assert tuple(int(part) for part in conn.transport.driver_version().split(".")[:2]) >= (
                6,
                1,
            )
            channel = conn.channel()
            try:
                assert isinstance(channel, Channel)
                assert channel.Client is redis.Redis
            finally:
                channel.close()


@pytest.mark.asyncio
async def test_scheduler_and_trigger_check_enqueue_and_worker_executes(
    async_client: AsyncClient,
    sync_session: Session,
    mock_public_dns: None,
) -> None:
    """Verify non-eager Celery/Kombu Redis enqueue from scheduler & API plus worker execution."""
    user = User(
        email=f"queue-{uuid.uuid4().hex[:8]}@example.com",
        full_name="Queue Tester",
        password_hash=hash_password("StrongPass123!"),
    )
    sync_session.add(user)
    sync_session.flush()

    now = datetime.now(UTC)
    monitor = Monitor(
        user_id=user.id,
        name="Kombu Queue Target",
        url="https://example.com/healthz",
        interval_seconds=60,
        next_check_at=now - timedelta(seconds=10),
        is_paused=False,
    )
    sync_session.add(monitor)
    sync_session.commit()

    orig_eager = celery_app.conf.task_always_eager
    orig_propagates = celery_app.conf.task_eager_propagates
    orig_broker = celery_app.conf.broker_url

    try:
        with ExitStack() as stack:
            redis_client = _enter_kombu_redis_env(stack)
            broker_url = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/0")
            celery_app.conf.broker_url = broker_url
            celery_app.conf.task_always_eager = False
            celery_app.conf.task_eager_propagates = False

            # 1. Scheduler default dispatch enqueues onto the Redis "checks" queue via Kombu
            dispatched_count = dispatch_due_monitors(sync_session, now=now)
            assert dispatched_count == 1
            assert redis_client.llen("checks") == 1

            update_queue_metrics(get_settings())
            assert QUEUE_HEALTHY._value.get() == 1.0
            assert QUEUE_DEPTH.labels(queue="checks")._value.get() >= 1.0

            # 2. API trigger-check succeeds (200) instead of 503 "Background queue unavailable"
            reg = await async_client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"api-queue-{uuid.uuid4().hex[:8]}@example.com",
                    "full_name": "API Queue User",
                    "password": "StrongPassword123!",
                },
            )
            assert reg.status_code == 201
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
            async_client.cookies.clear()

            # Re-disable eager mode because async_client fixture enabled it
            celery_app.conf.task_always_eager = False

            created = await async_client.post(
                "/api/v1/monitors",
                headers=headers,
                json={
                    "name": "API Triggered Service",
                    "url": "https://example.com/ready",
                    "interval_seconds": 60,
                },
            )
            assert created.status_code == 201
            api_monitor_id = created.json()["id"]

            trigger_res = await async_client.post(
                f"/api/v1/monitors/{api_monitor_id}/trigger-check",
                headers=headers,
            )
            assert trigger_res.status_code == 200
            assert redis_client.llen("checks") == 2

            # 3. Dequeue message via Kombu Redis channel and execute through registered Celery task
            with Connection(broker_url) as conn:
                channel = conn.channel()
                try:
                    msg = channel.basic_get("checks", no_ack=True)
                finally:
                    channel.close()

            assert msg is not None
            task_name = msg.headers["task"]
            assert task_name == "app.workers.tasks.execute_monitor_check"
            args, kwargs, _embed = msg.payload

            with respx.mock(assert_all_called=False) as respx_mock:
                respx_mock.get("https://example.com/healthz").mock(
                    return_value=httpx.Response(200, text="ok")
                )
                respx_mock.get("https://example.com/ready").mock(
                    return_value=httpx.Response(200, text="ok")
                )
                result = celery_app.tasks[task_name].apply(args=args, kwargs=kwargs).get()

            assert result["status"] == "completed"
            assert result["success"] is True

            checks = sync_session.scalars(
                select(MonitorCheck).where(MonitorCheck.monitor_id == uuid.UUID(args[0]))
            ).all()
            assert len(checks) == 1
            assert checks[0].success is True
    finally:
        celery_app.conf.task_always_eager = orig_eager
        celery_app.conf.task_eager_propagates = orig_propagates
        celery_app.conf.broker_url = orig_broker


def test_celery_app_registers_expected_tasks_and_queues() -> None:
    """Verify Celery worker task registration and queue routing table."""
    expected_routes = {
        "app.workers.tasks.execute_monitor_check": "checks",
        "app.workers.tasks.deliver_notification": "notifications",
        "app.workers.tasks.run_remediation": "remediations",
        "app.workers.tasks.cleanup_expired_data": "maintenance",
    }
    routes = celery_app.conf.task_routes or {}
    for task_name, queue_name in expected_routes.items():
        assert task_name in celery_app.tasks
        assert routes[task_name]["queue"] == queue_name


def test_scheduler_loop_single_iteration_runs_without_unexpected_error(
    sync_session: Session,
    mock_public_dns: None,
) -> None:
    """Verify run_scheduler_loop completes a due-monitor tick without Kombu VersionMismatch."""
    import threading
    import traceback

    from sqlalchemy.orm import sessionmaker

    from app.workers import scheduler as scheduler_mod

    user = User(
        email=f"loop-{uuid.uuid4().hex[:8]}@example.com",
        full_name="Loop Tester",
        password_hash=hash_password("StrongPass123!"),
    )
    sync_session.add(user)
    sync_session.flush()

    now = datetime.now(UTC)
    monitor = Monitor(
        user_id=user.id,
        name="Scheduler Loop Target",
        url="https://example.com/loop",
        interval_seconds=60,
        next_check_at=now - timedelta(seconds=5),
        is_paused=False,
    )
    sync_session.add(monitor)
    sync_session.commit()

    bind_engine = sync_session.get_bind()
    session_factory = sessionmaker(bind=bind_engine, class_=Session, expire_on_commit=False)

    orig_eager = celery_app.conf.task_always_eager
    orig_broker = celery_app.conf.broker_url
    orig_update_metrics = scheduler_mod.update_queue_metrics
    stop_event = threading.Event()
    unexpected_errors: list[str] = []

    def _stop_after_metrics(settings: Any) -> None:
        orig_update_metrics(settings)
        stop_event.set()

    try:
        with ExitStack() as stack:
            redis_client = _enter_kombu_redis_env(stack)
            celery_app.conf.broker_url = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/0")
            celery_app.conf.task_always_eager = False

            stack.enter_context(patch.object(scheduler_mod, "start_http_server"))
            stack.enter_context(
                patch.object(scheduler_mod, "get_sync_sessionmaker", return_value=session_factory)
            )
            stack.enter_context(
                patch.object(scheduler_mod, "update_queue_metrics", side_effect=_stop_after_metrics)
            )
            stack.enter_context(
                patch.object(
                    scheduler_mod.logger,
                    "exception",
                    side_effect=lambda event, **_kw: (
                        unexpected_errors.append(f"{event}: {traceback.format_exc()}"),
                        stop_event.set(),
                    ),
                )
            )

            scheduler_mod.run_scheduler_loop(stop_event=stop_event)

            assert unexpected_errors == []
            assert redis_client.llen("checks") == 1
    finally:
        celery_app.conf.task_always_eager = orig_eager
        celery_app.conf.broker_url = orig_broker
