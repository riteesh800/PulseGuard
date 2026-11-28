"""Celery task definitions for probes, notifications, remediation, and retention cleanup."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from app.core.async_helpers import run_sync
from app.core.config import get_settings
from app.core.db import get_sync_sessionmaker
from app.core.metrics import WORKER_TASK_DURATION_SECONDS, WORKER_TASKS_TOTAL
from app.models.monitor import Monitor, MonitorCheck
from app.models.user import RevokedToken
from app.monitoring.probe import execute_http_probe
from app.services.check_processor import record_check_and_evaluate_state
from app.services.notifications import dispatch_notification_event_sync
from app.services.remediation import execute_remediation_event_sync
from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(
    bind=True,
    name="app.workers.tasks.execute_monitor_check",
    autoretry_for=(OperationalError,),
    max_retries=2,
    retry_backoff=True,
    retry_jitter=True,
)
def execute_monitor_check(
    self: Any, monitor_id: str, dispatch_id: str | None = None
) -> dict[str, Any]:
    """Execute an HTTP/HTTPS check for a monitor and evaluate incident state."""
    task_name = "execute_monitor_check"
    start = time.perf_counter()
    cfg = get_settings()
    session_factory = get_sync_sessionmaker()

    try:
        parsed_monitor_id = uuid.UUID(monitor_id)
        parsed_dispatch_id = uuid.UUID(dispatch_id) if dispatch_id else None

        with session_factory() as session:
            monitor = session.scalar(select(Monitor).where(Monitor.id == parsed_monitor_id))
            if monitor is None:
                WORKER_TASKS_TOTAL.labels(task_name=task_name, status="skipped").inc()
                return {"status": "missing"}
            if monitor.is_paused:
                WORKER_TASKS_TOTAL.labels(task_name=task_name, status="skipped").inc()
                return {"status": "paused"}

            probe = run_sync(
                execute_http_probe(
                    monitor.url,
                    method=monitor.method,
                    timeout_seconds=monitor.timeout_seconds,
                    expected_status_codes=monitor.expected_status_codes,
                    latency_threshold_ms=monitor.latency_threshold_ms,
                    settings=cfg,
                )
            )
            eval_res = record_check_and_evaluate_state(
                session,
                monitor,
                probe,
                dispatch_id=parsed_dispatch_id,
            )

            for notif_id in eval_res.queued_notification_ids:
                deliver_notification.delay(str(notif_id))

            if eval_res.queued_remediation_id is not None:
                run_remediation.delay(str(eval_res.queued_remediation_id), False)

        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="success").inc()
        return {
            "status": "duplicate" if eval_res.duplicate_skipped else "completed",
            "check_id": str(eval_res.check.id),
            "success": eval_res.check.success,
        }
    except Exception:
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="failed").inc()
        logger.exception("worker_execute_monitor_check_failed", monitor_id=monitor_id)
        raise
    finally:
        WORKER_TASK_DURATION_SECONDS.labels(task_name=task_name).observe(
            time.perf_counter() - start
        )


@celery_app.task(
    bind=True,
    name="app.workers.tasks.deliver_notification",
    autoretry_for=(OperationalError,),
    max_retries=2,
    retry_backoff=True,
)
def deliver_notification(self: Any, notification_event_id: str) -> dict[str, Any]:
    """Asynchronously deliver a queued notification event."""
    task_name = "deliver_notification"
    start = time.perf_counter()
    session_factory = get_sync_sessionmaker()

    try:
        with session_factory() as session:
            event = dispatch_notification_event_sync(session, uuid.UUID(notification_event_id))
            status = event.status if event is not None else "missing"
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="success").inc()
        return {"status": status}
    except Exception:
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="failed").inc()
        logger.exception("worker_deliver_notification_failed", event_id=notification_event_id)
        raise
    finally:
        WORKER_TASK_DURATION_SECONDS.labels(task_name=task_name).observe(
            time.perf_counter() - start
        )


@celery_app.task(
    bind=True,
    name="app.workers.tasks.run_remediation",
    autoretry_for=(OperationalError,),
    max_retries=1,
)
def run_remediation(
    self: Any, remediation_event_id: str, is_manual_test: bool = False
) -> dict[str, Any]:
    """Execute a controlled HMAC-signed webhook remediation action."""
    task_name = "run_remediation"
    start = time.perf_counter()
    session_factory = get_sync_sessionmaker()

    try:
        with session_factory() as session:
            event = execute_remediation_event_sync(
                session,
                uuid.UUID(remediation_event_id),
                is_manual_test=is_manual_test,
            )
            status = event.status if event is not None else "missing"
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="success").inc()
        return {"status": status}
    except Exception:
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="failed").inc()
        logger.exception("worker_run_remediation_failed", event_id=remediation_event_id)
        raise
    finally:
        WORKER_TASK_DURATION_SECONDS.labels(task_name=task_name).observe(
            time.perf_counter() - start
        )


def run_retention_cleanup_sync(retention_days: int | None = None) -> dict[str, int]:
    """Purge check history older than retention_days and expired revoked tokens."""
    cfg = get_settings()
    days = retention_days if retention_days is not None else cfg.check_retention_days
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=days)
    session_factory = get_sync_sessionmaker()

    with session_factory() as session:
        checks_res = session.execute(
            delete(MonitorCheck).where(MonitorCheck.checked_at < cutoff)
        )
        tokens_res = session.execute(
            delete(RevokedToken).where(RevokedToken.expires_at < now)
        )
        session.commit()
        deleted_checks = int(checks_res.rowcount or 0)
        deleted_tokens = int(tokens_res.rowcount or 0)

    logger.info(
        "retention_cleanup_completed",
        retention_days=days,
        deleted_checks=deleted_checks,
        deleted_revoked_tokens=deleted_tokens,
    )
    return {
        "deleted_checks": deleted_checks,
        "deleted_revoked_tokens": deleted_tokens,
    }


@celery_app.task(name="app.workers.tasks.cleanup_expired_data")
def cleanup_expired_data() -> dict[str, int]:
    """Periodic retention task invoked by the scheduler."""
    task_name = "cleanup_expired_data"
    start = time.perf_counter()
    try:
        result = run_retention_cleanup_sync()
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="success").inc()
        return result
    except Exception:
        WORKER_TASKS_TOTAL.labels(task_name=task_name, status="failed").inc()
        logger.exception("retention_cleanup_failed")
        raise
    finally:
        WORKER_TASK_DURATION_SECONDS.labels(task_name=task_name).observe(
            time.perf_counter() - start
        )
