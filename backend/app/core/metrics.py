"""Prometheus metrics with strictly bounded low-cardinality labels."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

# API Metrics
HTTP_REQUESTS_TOTAL = Counter(
    "pulseguard_http_requests_total",
    "Total HTTP requests served by the PulseGuard API",
    labelnames=("method", "route", "status_code"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "pulseguard_http_request_duration_seconds",
    "HTTP request latency in seconds",
    labelnames=("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

HTTP_ERRORS_TOTAL = Counter(
    "pulseguard_http_errors_total",
    "Total HTTP 5xx responses returned by the PulseGuard API",
    labelnames=("method", "route"),
)

# Monitoring Check Metrics
MONITOR_CHECKS_TOTAL = Counter(
    "pulseguard_monitor_checks_total",
    "Total monitor probes executed",
    labelnames=("outcome", "error_category"),
)

MONITOR_CHECK_DURATION_SECONDS = Histogram(
    "pulseguard_monitor_check_duration_seconds",
    "Target probe response latency in seconds",
    labelnames=("outcome",),
    buckets=(0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)

# Worker & Queue Metrics
WORKER_TASKS_TOTAL = Counter(
    "pulseguard_worker_tasks_total",
    "Total background Celery tasks processed",
    labelnames=("task_name", "status"),
)

WORKER_TASK_DURATION_SECONDS = Histogram(
    "pulseguard_worker_task_duration_seconds",
    "Celery task execution time in seconds",
    labelnames=("task_name",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0, 30.0),
)

QUEUE_DEPTH = Gauge(
    "pulseguard_queue_depth",
    "Number of tasks waiting in Redis broker queues",
    labelnames=("queue",),
)

QUEUE_HEALTHY = Gauge(
    "pulseguard_queue_healthy",
    "1 when Redis broker queue inspection succeeds, 0 otherwise",
)

# Scheduler Metrics
SCHEDULER_DISPATCHED_TOTAL = Counter(
    "pulseguard_scheduler_dispatched_total",
    "Total monitor check jobs enqueued by the scheduler",
)

SCHEDULER_DELAY_SECONDS = Histogram(
    "pulseguard_scheduler_delay_seconds",
    "Difference between scheduled next_check_at and dispatch time in seconds",
    buckets=(0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0),
)

SCHEDULER_HEARTBEAT_TIMESTAMP = Gauge(
    "pulseguard_scheduler_last_poll_timestamp_seconds",
    "Unix timestamp of the last successful scheduler poll",
)

# Incident, Notification & Remediation Metrics
OPEN_INCIDENTS_GAUGE = Gauge(
    "pulseguard_open_incidents",
    "Current count of open incidents across PulseGuard",
)

NOTIFICATIONS_TOTAL = Counter(
    "pulseguard_notifications_total",
    "Notification delivery attempts by provider and status",
    labelnames=("provider", "status"),
)

REMEDIATIONS_TOTAL = Counter(
    "pulseguard_remediations_total",
    "Webhook remediation execution outcomes",
    labelnames=("status",),
)

# ML Anomaly & Outage Risk Metrics
ML_PREDICTIONS_TOTAL = Counter(
    "pulseguard_ml_predictions_total",
    "Total ML monitor outage risk predictions served",
    labelnames=("risk_level",),
)

ML_PREDICTION_DURATION_SECONDS = Histogram(
    "pulseguard_ml_prediction_duration_seconds",
    "ML risk inference duration in seconds",
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25),
)
