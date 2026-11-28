"""Celery application configuration and worker observability hooks."""

from __future__ import annotations

import structlog
from celery import Celery
from celery.signals import worker_ready, worker_shutting_down
from prometheus_client import start_http_server

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = structlog.get_logger(__name__)
settings = get_settings()

celery_app = Celery(
    "pulseguard",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    task_routes={
        "app.workers.tasks.execute_monitor_check": {"queue": "checks"},
        "app.workers.tasks.deliver_notification": {"queue": "notifications"},
        "app.workers.tasks.run_remediation": {"queue": "remediations"},
        "app.workers.tasks.cleanup_expired_data": {"queue": "maintenance"},
    },
    task_default_queue="checks",
)


@worker_ready.connect
def _on_worker_ready(**_kwargs: object) -> None:
    cfg = get_settings()
    configure_logging(log_level=cfg.log_level, log_format=cfg.log_format, service="worker")
    try:
        start_http_server(cfg.worker_metrics_port)
        logger.info("worker_metrics_server_started", port=cfg.worker_metrics_port)
    except OSError as exc:
        logger.warning("worker_metrics_server_skipped", error=str(exc))


@worker_shutting_down.connect
def _on_worker_shutdown(**_kwargs: object) -> None:
    logger.info("worker_shutting_down_gracefully")
