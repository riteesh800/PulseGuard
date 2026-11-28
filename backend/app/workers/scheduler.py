"""Stateless PostgreSQL-driven scheduler process for due monitor checks and retention."""

from __future__ import annotations

import signal
import threading
import time
import typing
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import redis
import structlog
from prometheus_client import start_http_server
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_sync_sessionmaker
from app.core.logging import configure_logging
from app.core.metrics import (
    QUEUE_DEPTH,
    QUEUE_HEALTHY,
    SCHEDULER_DELAY_SECONDS,
    SCHEDULER_DISPATCHED_TOTAL,
    SCHEDULER_HEARTBEAT_TIMESTAMP,
)
from app.models.monitor import Monitor
from app.workers.tasks import cleanup_expired_data, execute_monitor_check

logger = structlog.get_logger(__name__)

DispatchFn = Callable[[str, str], object]


def _default_dispatch(monitor_id: str, dispatch_id: str) -> object:
    return execute_monitor_check.delay(monitor_id, dispatch_id)


def dispatch_due_monitors(
    session: Session,
    *,
    now: datetime | None = None,
    batch_size: int = 100,
    dispatch_fn: DispatchFn = _default_dispatch,
) -> int:
    """Atomically claim due monitors, advance next_check_at, and enqueue check tasks."""
    current_time = now or datetime.now(UTC)

    stmt = (
        select(Monitor)
        .where(Monitor.is_paused.is_(False), Monitor.next_check_at <= current_time)
        .order_by(Monitor.next_check_at.asc())
        .limit(batch_size)
    )
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    due_monitors = session.scalars(stmt).all()
    if not due_monitors:
        return 0

    dispatched_items: list[tuple[str, str, float]] = []
    for monitor in due_monitors:
        scheduled_at = (
            monitor.next_check_at.replace(tzinfo=UTC)
            if monitor.next_check_at.tzinfo is None
            else monitor.next_check_at
        )
        lag = max(0.0, (current_time - scheduled_at).total_seconds())
        monitor.next_check_at = current_time + timedelta(seconds=monitor.interval_seconds)
        dispatch_id = str(uuid.uuid4())
        dispatched_items.append((str(monitor.id), dispatch_id, lag))

    session.commit()

    for monitor_id, dispatch_id, lag in dispatched_items:
        dispatch_fn(monitor_id, dispatch_id)
        SCHEDULER_DISPATCHED_TOTAL.inc()
        SCHEDULER_DELAY_SECONDS.observe(lag)

    return len(dispatched_items)


def update_queue_metrics(settings: Settings) -> None:
    """Sample Redis Celery queue lengths into Prometheus gauges."""
    try:
        client = redis.Redis.from_url(settings.celery_broker_url, socket_timeout=2.0)
        for queue_name in ("checks", "notifications", "remediations", "maintenance"):
            length = typing.cast(int, client.llen(queue_name))
            QUEUE_DEPTH.labels(queue=queue_name).set(length)
        QUEUE_HEALTHY.set(1)
    except Exception as exc:
        QUEUE_HEALTHY.set(0)
        logger.warning("scheduler_redis_health_check_failed", error=str(exc))


def run_scheduler_loop(stop_event: threading.Event | None = None) -> None:
    """Run the polling scheduler loop until stop_event is set."""
    cfg = get_settings()
    configure_logging(log_level=cfg.log_level, log_format=cfg.log_format, service="scheduler")
    session_factory = get_sync_sessionmaker()

    try:
        start_http_server(cfg.scheduler_metrics_port)
        logger.info("scheduler_metrics_server_started", port=cfg.scheduler_metrics_port)
    except OSError as exc:
        logger.warning("scheduler_metrics_server_skipped", error=str(exc))

    stop = stop_event or threading.Event()
    last_retention_run = time.monotonic()
    backoff_seconds = cfg.scheduler_poll_interval_seconds

    logger.info(
        "scheduler_started",
        poll_interval_seconds=cfg.scheduler_poll_interval_seconds,
        retention_interval_seconds=cfg.retention_cleanup_interval_seconds,
    )

    while not stop.is_set():
        try:
            with session_factory() as session:
                dispatched = dispatch_due_monitors(session)
            if dispatched > 0:
                logger.info("scheduler_dispatched_batch", count=dispatched)

            update_queue_metrics(cfg)
            SCHEDULER_HEARTBEAT_TIMESTAMP.set(time.time())

            if time.monotonic() - last_retention_run >= cfg.retention_cleanup_interval_seconds:
                cleanup_expired_data.delay()
                last_retention_run = time.monotonic()

            backoff_seconds = cfg.scheduler_poll_interval_seconds
        except (SQLAlchemyError, redis.RedisError) as exc:
            logger.warning(
                "scheduler_transient_dependency_error",
                error=str(exc),
                retry_in_seconds=backoff_seconds,
            )
            backoff_seconds = min(backoff_seconds * 2, 30)
        except Exception:
            logger.exception("scheduler_unexpected_error")

        stop.wait(timeout=backoff_seconds)

    logger.info("scheduler_stopped_gracefully")


def main() -> None:
    """CLI entrypoint for the standalone scheduler service."""
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        logger.info("scheduler_signal_received", signal=signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    run_scheduler_loop(stop_event=stop_event)


if __name__ == "__main__":
    main()
