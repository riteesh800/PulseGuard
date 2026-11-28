# Observability Guide — Metrics, Logs, Dashboards & Alerts

## 1. Prometheus Metrics

PulseGuard exposes low-cardinality metrics on:
- **API:** `GET /metrics` (port `8000`; guarded by `METRICS_AUTH_TOKEN` when configured — mandatory in `APP_ENV=production`)
- **Worker:** `http://worker:9101/`
- **Scheduler:** `http://scheduler:9102/`

Implemented metrics (`backend/app/core/metrics.py`):
- `pulseguard_http_requests_total{method, route, status_code}`
- `pulseguard_http_request_duration_seconds{method, route}`
- `pulseguard_http_errors_total{method, route}`
- `pulseguard_monitor_checks_total{outcome, error_category}`
- `pulseguard_monitor_check_duration_seconds{outcome}`
- `pulseguard_worker_tasks_total{task_name, status}`
- `pulseguard_worker_task_duration_seconds{task_name}`
- `pulseguard_queue_depth{queue}`
- `pulseguard_queue_healthy`
- `pulseguard_scheduler_dispatched_total`
- `pulseguard_scheduler_delay_seconds`
- `pulseguard_scheduler_last_poll_timestamp_seconds`
- `pulseguard_open_incidents`
- `pulseguard_notifications_total{provider, status}`
- `pulseguard_remediations_total{status}`

**High-cardinality rule:** `user_id`, `monitor_id`, full URLs, and tokens are **never** used as Prometheus labels.

## 2. Structured Logs (Loki + Grafana Alloy)

- `backend/app/core/logging.py` configures `structlog` JSON output (`LOG_FORMAT=json`) with `timestamp`, `level`, `service`, `request_id`, and event fields.
- Sensitive keys (`password`, `secret`, `token`, `authorization`, `cookie`, `webhook_url`, `api_key`, `dsn`) are automatically masked to `[REDACTED]`.
- `monitoring/alloy/config.alloy` discovers PulseGuard Docker containers, extracts `level` and `service` labels, and forwards logs to Loki (`http://loki:3100`).

## 3. Provisioned Grafana Dashboards

Located in `monitoring/grafana/dashboards/`:
1. `pulseguard-service-health.json` — service up status, API RPS, P95 latency, 5xx errors.
2. `pulseguard-monitoring-throughput.json` — monitor check rates by outcome, P50/P95 probe latency, failures by error category.
3. `pulseguard-worker-queue-health.json` — Redis queue depth, queue health, scheduler heartbeat age & dispatch lag, worker task rate.
4. `pulseguard-incidents-remediation.json` — open incident gauge, notification & remediation counts, and live Loki application logs.

## 4. Infrastructure Alert Rules

Defined in `monitoring/prometheus/alerts.yml` and routed to `monitoring/alertmanager/alertmanager.yml` (`local-demo-null` receiver for credential-free local demos):
- `PulseGuardAPIDown`, `PulseGuardAPIHighErrorRate`, `PulseGuardAPIHighLatency`
- `PulseGuardWorkerUnavailable`, `PulseGuardSchedulerStalled`
- `PulseGuardQueueBacklog`, `PulseGuardRedisQueueUnhealthy`
